"""
Blind human evaluation of explanations (CT-4.3.3; also covers CT-3.2.4)

    python scripts/explanation_human_eval.py               # template explanations (no LLM)
    python scripts/explanation_human_eval.py --llm --rpm 8 # + LLM explanations (needs GEMINI_API_KEY)
    python scripts/explanation_human_eval.py --summarize data/eval/human_eval/scores_*.csv

Sample: SAMPLE_SPEC items of the `test` split (every failure type, joint
causes, two-root causes, correct runs, masked faults). Each is replayed with
the reference corrector, its fact sheet built (explain.facts), and explained
by each generator. Every (item, generator) pair gets a random blind id.

Reviewers see, per blind id, ONLY the facts the generator was given and the
explanation: not the run, the test case or which generator wrote it. They
score, 1-5:

  accuracy      every statement is true of this run's facts
  groundedness  every statement is backed by a cited fact; nothing about
                why it happened beyond what the facts show
  clarity       a developer understands, in one read, which agent failed and why

and copy any unsupported claim word for word. The key (blind id -> item,
generator) stays in key.json until `--summarize`, which reports mean scores
per generator and verdict, the share of explanations with an unsupported
claim, and agreement between reviewers.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import random
import statistics
from itertools import combinations
from pathlib import Path
from typing import Callable, Iterable, Optional

from causal_engine.blame import score_trace
from causal_engine.cases import run_case
from causal_engine.intervention import ReferenceCorrector
from classifier.tagging import tag_report
from explain.facts import build_facts
from explain.generator import template_explanation

HUMAN_EVAL_DIR = Path(__file__).resolve().parents[1] / "data" / "eval" / "human_eval"
CRITERIA = ("accuracy", "groundedness", "clarity")
SCORE_COLUMNS = ("blind_id",) + CRITERIA + ("unsupported_claims", "notes", "reviewer")
SEED = 4303
SAMPLE_SPEC = {  # (kind/verdict selector) -> how many
    "single_per_type": 3,    # x 5 failure types
    "joint": 3,
    "multi_root": 2,
    "golden": 2,
    "masked": 2,
}


def _spread(name: str) -> str:
    return hashlib.sha1(("human-eval:" + name).encode()).hexdigest()


def select_items(items: list) -> list:
    test = [i for i in items if i.split == "test"]
    pick = lambda pool, n: sorted(pool, key=lambda i: _spread(i.name))[:n]  # noqa: E731
    out = []
    singles = [i for i in test if i.kind == "single" and i.status == "labelled"]
    for t in sorted({i.faults[0]["failure_type"] for i in singles}):
        out += pick([i for i in singles if i.faults[0]["failure_type"] == t], SAMPLE_SPEC["single_per_type"])
    multi = [i for i in test if i.kind == "multi" and i.status == "labelled"]
    out += pick([i for i in multi if i.expected_verdict == "joint_cause"], SAMPLE_SPEC["joint"])
    out += pick([i for i in multi if i.expected_verdict == "root_cause"], SAMPLE_SPEC["multi_root"])
    out += pick([i for i in test if i.kind == "golden"], SAMPLE_SPEC["golden"])
    out += pick([i for i in test if i.status == "masked"], SAMPLE_SPEC["masked"])
    return out


def facts_for(item) -> dict:
    case = item.as_test_case()
    trace = run_case(case)[0]
    report = score_trace(trace, ReferenceCorrector(), case)
    tag_report(report, trace)
    return build_facts(report.to_dict())


def build_kit(items: list, explainers: dict[str, Callable[[dict], object]], *, log: Callable = print) -> dict:
    """-> {"entries": [...], "key": {...}}. `explainers`: generator name -> facts -> Explanation."""
    entries = []
    for n, item in enumerate(select_items(items), 1):
        facts = facts_for(item)
        for gen, explain in explainers.items():
            exp = explain(facts).to_dict()
            entries.append({"item": item.name, "generator": gen, "verdict": facts.get("verdict"),
                            "model_used": exp.get("model_used"),
                            "fallback": bool((exp.get("guardrail") or {}).get("fallback_reason")),
                            "facts": facts, "text": exp["text"], "claims": exp["claims"]})
        log(f"[{n}] {item.name}  {facts.get('verdict')}")
    rng = random.Random(SEED)
    rng.shuffle(entries)
    key = {}
    for i, e in enumerate(entries, 1):
        e["blind_id"] = f"B{i:02d}"
        key[e["blind_id"]] = {"item": e["item"], "generator": e["generator"], "verdict": e["verdict"],
                              "model_used": e["model_used"], "fallback": e["fallback"]}
    return {"entries": entries, "key": key}


def _fact_rows(facts: dict) -> list[str]:
    rows = []
    for k, v in facts.items():
        text = json.dumps(v) if isinstance(v, (list, dict)) else ("null" if v is None else str(v))
        rows.append(f"| `{k}` | {text.replace('|', '/')} |")
    return rows


def render_sheet(entries: list) -> str:
    """The reviewers' sheet: blind id, facts, explanation. Nothing else."""
    lines = ["# Explanation review sheet (blind)", "",
             "For each entry, read the facts, then the explanation, and score it in your CSV "
             "(`scores_<your name>.csv`, from `scores_blank.csv`):", "",
             "- **accuracy (1-5):** every statement is true of these facts.",
             "- **groundedness (1-5):** every statement is backed by the facts; nothing about *why* "
             "beyond what they show.",
             "- **clarity (1-5):** a developer understands, in one read, which agent failed and why.",
             "- **unsupported_claims:** copy any claim the facts don't support, word for word.", "",
             "Don't open `key.json` until everyone has scored.", ""]
    for e in sorted(entries, key=lambda e: e["blind_id"]):
        lines += ["---", "", f"## {e['blind_id']}", "", "| Fact | Value |", "|---|---|", *_fact_rows(e["facts"]), "",
                  "**Explanation:**", "", f"> {e['text']}", ""]
    return "\n".join(lines) + "\n"


def score_template(entries: list) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(SCORE_COLUMNS)
    for e in sorted(entries, key=lambda e: e["blind_id"]):
        w.writerow([e["blind_id"]] + [""] * (len(SCORE_COLUMNS) - 1))
    return buf.getvalue()


def write_kit(kit: dict, out_dir: Path = HUMAN_EVAL_DIR) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {"sheet.md": render_sheet(kit["entries"]), "scores_blank.csv": score_template(kit["entries"]),
             "key.json": json.dumps(kit["key"], indent=1, sort_keys=True) + "\n"}
    for name, text in paths.items():
        (out_dir / name).write_text(text, encoding="utf-8", newline="\n")
    return [out_dir / n for n in paths]


# ---------------------------------------------------------------------
# summary
# ---------------------------------------------------------------------
def read_scores(paths: Iterable[Path]) -> list[dict]:
    rows = []
    for p in paths:
        with open(p, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                if all((r.get(c) or "").strip().isdigit() for c in CRITERIA):
                    r = dict(r)
                    r["reviewer"] = (r.get("reviewer") or "").strip() or Path(p).stem.replace("scores_", "")
                    rows.append(r)
    return rows


def summarize(rows: list[dict], key: dict) -> dict:
    by_gen: dict[str, list] = {}
    for r in rows:
        k = key.get(r["blind_id"])
        if k:
            by_gen.setdefault(k["generator"], []).append((r, k))
    out = {"reviewers": sorted({r["reviewer"] for r in rows}), "scored": len(rows), "generators": {}}
    for gen, pairs in sorted(by_gen.items()):
        g = {c: statistics.fmean(int(r[c]) for r, _ in pairs) for c in CRITERIA}
        g["n_scores"] = len(pairs)
        g["unsupported_share"] = sum(bool((r.get("unsupported_claims") or "").strip()) for r, _ in pairs) / len(pairs)
        g["low_share"] = sum(min(int(r[c]) for c in CRITERIA) <= 2 for r, _ in pairs) / len(pairs)
        verdicts: dict[str, list] = {}
        for r, k in pairs:
            verdicts.setdefault(k["verdict"], []).append(r)
        g["by_verdict"] = {v: {c: statistics.fmean(int(r[c]) for r in rs) for c in CRITERIA}
                           for v, rs in sorted(verdicts.items())}
        g["flagged"] = sorted({(r["blind_id"], k["item"], (r.get("unsupported_claims") or "").strip())
                               for r, k in pairs if (r.get("unsupported_claims") or "").strip()})
        out["generators"][gen] = g
    out["agreement"] = agreement(rows)
    return out


def agreement(rows: list[dict]) -> Optional[dict]:
    """Pairwise between reviewers on the same blind id: exact and within-1 agreement."""
    by_id: dict[str, dict] = {}
    for r in rows:
        by_id.setdefault(r["blind_id"], {})[r["reviewer"]] = r
    exact = within1 = total = 0
    for scored in by_id.values():
        for a, b in combinations(sorted(scored), 2):
            for c in CRITERIA:
                d = abs(int(scored[a][c]) - int(scored[b][c]))
                exact += d == 0
                within1 += d <= 1
                total += 1
    if not total:
        return None
    return {"pairs": total, "exact": exact / total, "within_1": within1 / total}


def render_summary(s: dict) -> str:
    lines = ["# Explanation human evaluation: summary (generated)", "",
             f"Reviewers: {', '.join(s['reviewers']) or '-'} · scores: {s['scored']}", "",
             "| Generator | Accuracy | Groundedness | Clarity | With an unsupported claim | Any score <= 2 | Scores |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for gen, g in s["generators"].items():
        lines.append(f"| {gen} | {g['accuracy']:.2f} | {g['groundedness']:.2f} | {g['clarity']:.2f} | "
                     f"{g['unsupported_share']:.0%} | {g['low_share']:.0%} | {g['n_scores']} |")
    if s["agreement"]:
        a = s["agreement"]
        lines += ["", f"Agreement between reviewers: exact {a['exact']:.0%}, within one point {a['within_1']:.0%} "
                      f"({a['pairs']} paired scores)."]
    for gen, g in s["generators"].items():
        if g["flagged"]:
            lines += ["", f"Unsupported claims flagged ({gen}):", ""]
            lines += [f"- {b} ({item}): {claim}" for b, item, claim in g["flagged"]]
    return "\n".join(lines) + "\n"


def template_explainer() -> Callable[[dict], object]:
    return template_explanation


def llm_explainer(client, model: Optional[str] = None) -> Callable[[dict], object]:
    """`model`: None = the product's explanation model (EXPLANATION_MODEL); a
    cheaper one (e.g. gemini-3.5-flash-lite) when quota is short. The key
    records which model wrote each explanation."""
    from explain.generator import LLMExplainer

    return LLMExplainer(client, model=model).explain


def digest(entries: list) -> str:
    """Stable fingerprint of the template part of a kit (tests)."""
    payload = sorted((e["item"], e["generator"], e["text"]) for e in entries if e["generator"] == "template")
    return hashlib.sha1(json.dumps(payload).encode()).hexdigest()


__all__ = ["CRITERIA", "HUMAN_EVAL_DIR", "build_kit", "llm_explainer", "read_scores", "render_sheet",
           "render_summary", "select_items", "summarize", "template_explainer", "write_kit"]
