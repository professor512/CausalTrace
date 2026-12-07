"""
Labelled training dataset — CausalTrace (CT-3.1.2)

    ds = build_dataset()                    # run + blame-score every scenario
    ds.write_csv(DEFAULT_DATASET_PATH)      # one row per node of every kept run
    rows = load_rows(DEFAULT_DATASET_PATH)  # read it back
    train = classification_rows(rows)       # the blamed, labelled nodes

For each scenario (`classifier.scenarios`):

  1. Run the pipeline under a Trace and check the answer against the
     scenario's independent oracle.
  2. Golden scenario wrong  -> the whole base query (group) is INVALID: the
     clean pipeline disagrees with the oracle, so none of its variants can
     be labelled. Recorded with the clean answer, never trained on.
  3. Injected scenario right -> dropped as `masked` (the fault had no effect
     on the outcome; nothing to classify).
  4. Otherwise score blame with the ReferenceCorrector (deterministic, free;
     the same oracle the Phase 2 validation uses) and keep the run only if
     the causal engine blames exactly the hooked node (`root_cause`,
     `root_causes == [ground_truth_role]`); else `misattributed`.
  5. Emit one row per recorded node: features (`classifier.features`, hooks
     stripped), `blamed` (blame > 0) and `label` (the failure type on the
     hooked node, empty elsewhere). The committed CSV keeps only the
     classifier rows (blamed + labelled); `Dataset.rows()` has every node,
     which is what the graph model (`classifier.gnn`) needs.

`seed_case` marks runs that reproduce one of the 4 Phase 1 seed scenarios
exactly; `seed_group` marks every run sharing a seed scenario's base query.
Seed groups are held out of the shipped model's training data
(`classifier.model.default_training_rows`), so the milestone demo cases are
always classified out-of-sample.

The CSV is committed (data/failure_classifier/dataset_v2.csv) for review and
reproducibility; `scripts/generate_failure_dataset.py --check` regenerates it
and fails on any difference.
"""
from __future__ import annotations

import csv
import io
import math
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from causal_engine.blame import ROOT_CAUSE, score_trace  # noqa: E402
from causal_engine.cases import CASES, run_case  # noqa: E402
from causal_engine.intervention import ReferenceCorrector  # noqa: E402
from classifier.features import FEATURE_NAMES, node_features  # noqa: E402
from classifier.scenarios import Scenario, generate_scenarios, seed_matches  # noqa: E402
from classifier.taxonomy import FAILURE_TYPES  # noqa: E402

DATASET_VERSION = "v2"  # v2 (CT-4.4.2): + io_decision_overridden; same scenarios and labels as v1
DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "failure_classifier"
DEFAULT_DATASET_PATH = DATA_DIR / f"dataset_{DATASET_VERSION}.csv"

META_COLUMNS = (
    "scenario", "group", "intent", "hook", "failure_type", "ground_truth_role",
    "seed_case", "seed_group", "position", "agent_role", "blamed", "label",
)
COLUMNS = META_COLUMNS + FEATURE_NAMES

# drop reasons
INVALID_GROUP = "invalid_group"
MASKED = "masked"
MISATTRIBUTED = "misattributed"
PIPELINE_ERROR = "pipeline_error"


@dataclass
class RunRecord:
    scenario: Scenario
    seed_case: Optional[str]
    seed_group: bool
    verdict: str
    nodes: list  # node_features() rows

    def rows(self) -> list[dict]:
        s = self.scenario
        out = []
        for pos, n in enumerate(self.nodes):
            out.append({
                "scenario": s.name, "group": s.group, "intent": s.intent, "hook": s.hook,
                "failure_type": s.failure_type, "ground_truth_role": s.ground_truth_role,
                "seed_case": self.seed_case or "", "seed_group": self.seed_group, "position": pos,
                "agent_role": n["agent_role"], "blamed": n["blame"] > 0,
                "label": s.failure_type if n["agent_role"] == s.ground_truth_role else "",
                "features": n["features"],
            })
        return out


@dataclass
class Dataset:
    runs: list = field(default_factory=list)
    dropped: list = field(default_factory=list)          # (scenario name, reason, detail)
    invalid_groups: dict = field(default_factory=dict)   # group -> clean answer
    n_scenarios: int = 0
    n_golden: int = 0

    def rows(self) -> list[dict]:
        return [r for run in self.runs for r in run.rows()]

    def drop_counts(self) -> Counter:
        return Counter(reason for _, reason, _ in self.dropped)

    def label_counts(self) -> Counter:
        return Counter((r.scenario.failure_type, r.scenario.ground_truth_role) for r in self.runs)

    def write_csv(self, path: Path, *, all_nodes: bool = False) -> Path:
        """Default: the classifier rows only (what the committed file holds).
        `all_nodes=True` writes every node of every kept run (the GNN's view)."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = self.rows() if all_nodes else classification_rows(self.rows())
        path.write_text(rows_to_csv(rows), encoding="utf-8")
        return path


def build_dataset(
    scenarios: Optional[Iterable[Scenario]] = None,
    *,
    corrector=None,
    seed_cases=CASES,
) -> Dataset:
    scenarios = list(scenarios) if scenarios is not None else generate_scenarios()
    corrector = corrector or ReferenceCorrector()
    ds = Dataset(n_scenarios=len(scenarios), n_golden=sum(s.golden for s in scenarios))

    seed_groups = {s.group for s in scenarios if seed_matches(s, seed_cases)}
    for s in scenarios:  # golden first: decides which groups are valid
        if not s.golden:
            continue
        _, run, ok = run_case(s.as_test_case())
        if not ok:
            ds.invalid_groups[s.group] = run.final_output.get("response_text")

    for s in scenarios:
        if s.golden:
            continue
        if s.group in ds.invalid_groups:
            ds.dropped.append((s.name, INVALID_GROUP, "clean run disagrees with the oracle"))
            continue
        case = s.as_test_case()
        try:
            trace, _, ok = run_case(case)
        except Exception as exc:  # noqa: BLE001 - a crashing fault is recorded, not fatal
            ds.dropped.append((s.name, PIPELINE_ERROR, repr(exc)))
            continue
        if ok:
            ds.dropped.append((s.name, MASKED, "injected fault did not change the outcome"))
            continue
        report = score_trace(trace, corrector, case)
        if report.verdict != ROOT_CAUSE or report.root_causes != [s.ground_truth_role]:
            ds.dropped.append((s.name, MISATTRIBUTED, f"{report.verdict} {report.root_causes}"))
            continue
        ds.runs.append(RunRecord(
            scenario=s, seed_case=seed_matches(s, seed_cases), seed_group=s.group in seed_groups,
            verdict=report.verdict, nodes=node_features(trace.to_dict(), report.to_dict()),
        ))
    return ds


# ---------------------------------------------------------------------
# CSV io (NaN <-> empty cell, bools as 0/1)
# ---------------------------------------------------------------------
def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        if math.isnan(v):
            return ""
        return repr(round(v, 6))
    return str(v)


def rows_to_csv(rows: Iterable[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLUMNS)
    for r in rows:
        w.writerow([_cell(r[c]) for c in META_COLUMNS] + [_cell(r["features"][n]) for n in FEATURE_NAMES])
    return buf.getvalue()


def rows_from_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in META_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"dataset is missing columns: {missing}")
    rows = []
    for rec in reader:
        row = {c: rec[c] for c in META_COLUMNS}
        row["blamed"] = rec["blamed"] == "1"
        row["seed_group"] = rec["seed_group"] == "1"
        row["position"] = int(rec["position"])
        for key in ("hook", "failure_type", "ground_truth_role", "label", "seed_case"):
            row[key] = rec[key] or None
        row["features"] = {n: (float(rec[n]) if rec.get(n) not in (None, "") else float("nan"))
                           for n in FEATURE_NAMES if n in rec}
        rows.append(row)
    return rows


def load_rows(path: Path = DEFAULT_DATASET_PATH) -> list[dict]:
    return rows_from_csv(Path(path).read_text(encoding="utf-8"))


def classification_rows(rows: Iterable[dict]) -> list[dict]:
    """The classifier's training/eval unit: blamed nodes that carry a label."""
    out = [r for r in rows if r["blamed"] and r["label"]]
    bad = {r["label"] for r in out} - set(FAILURE_TYPES)
    if bad:
        raise ValueError(f"labels outside the taxonomy: {sorted(bad)}")
    return out


# ---------------------------------------------------------------------
# dataset card
# ---------------------------------------------------------------------
def dataset_card(ds: Dataset) -> str:
    rows = ds.rows()
    labelled = classification_rows(rows)
    by_class = Counter(r["label"] for r in labelled)
    by_class_role = Counter((r["label"], r["agent_role"]) for r in labelled)
    by_hook = Counter(r.scenario.hook for r in ds.runs)
    drops = ds.drop_counts()
    groups = sorted({r.scenario.group for r in ds.runs})
    lines = [
        f"# Failure-classifier dataset {DATASET_VERSION} — card",
        "",
        "Generated by `python scripts/generate_failure_dataset.py` (CT-3.1.2). Deterministic:",
        "`--check` regenerates it and fails on any difference. Do not edit by hand.",
        "",
        "## Size",
        "",
        "| | count |",
        "|---|---:|",
        f"| scenarios generated (golden + single-fault) | {ds.n_scenarios} ({ds.n_golden} golden) |",
        f"| base queries (groups) kept | {len(groups)} |",
        f"| labelled failed runs kept | {len(ds.runs)} |",
        f"| node rows (all nodes of kept runs) | {len(rows)} |",
        f"| classifier rows (blamed + labelled) | {len(labelled)} |",
        f"| runs in seed groups (held out of the shipped model) | {sum(r.seed_group for r in ds.runs)} |",
        "",
        "## Classes (classifier rows)",
        "",
        "| failure type | rows | by node |",
        "|---|---:|---|",
    ]
    for ft in FAILURE_TYPES:
        roles = ", ".join(f"{role} {n}" for (lab, role), n in sorted(by_class_role.items()) if lab == ft)
        lines.append(f"| `{ft}` | {by_class.get(ft, 0)} | {roles} |")
    lines += ["", "## Faults (hooks)", "", "| hook | kept runs |", "|---|---:|"]
    lines += [f"| `{h}` | {n} |" for h, n in sorted(by_hook.items())]
    lines += ["", "## Dropped scenarios", "", "| reason | count | meaning |", "|---|---:|---|"]
    meaning = {
        INVALID_GROUP: "the clean pipeline already disagrees with the oracle on this base query",
        MASKED: "the injected fault did not change the final answer",
        MISATTRIBUTED: "reference blame did not single out the hooked node",
        PIPELINE_ERROR: "the pipeline raised",
    }
    for reason in (INVALID_GROUP, MASKED, MISATTRIBUTED, PIPELINE_ERROR):
        lines.append(f"| `{reason}` | {drops.get(reason, 0)} | {meaning[reason]} |")
    if ds.invalid_groups:
        lines += ["", "### Invalid base queries (pipeline limitations found by the oracle)", "",
                  "| group | clean pipeline answered |", "|---|---|"]
        lines += [f"| `{g}` | {str(a)[:90]} |" for g, a in sorted(ds.invalid_groups.items())]
    lines.append("")
    return "\n".join(lines)


__all__ = [
    "COLUMNS", "DEFAULT_DATASET_PATH", "Dataset", "RunRecord", "build_dataset", "classification_rows",
    "dataset_card", "load_rows", "rows_from_csv", "rows_to_csv",
]
