"""
CausalTrace with the LLM corrector on a fixed sample (CT-4.3.1, 4.3.4)

The reference corrector is an oracle: it "corrects" an agent by removing the
exact fault-injection hook that also defines the ground truth, so its scores
validate the blame scoring, not the method. The LLM corrector has to infer a
correct output from the agent's input alone, with no knowledge of the fault:
these are the method's real numbers.

    python scripts/run_evaluation.py --corrector llm --rpm 8 [--limit N]

Sample (deterministic; `test` split): up to PER_TYPE single faults per
failure type, MULTI two-fault items (half joint), NOT_FAILED items whose
answer is right (golden + masked, for false alarms), every organic failure
(the reference corrector cannot fix those at all), and every labelled failure
of the LLM-agent subset (recorded traces). Downstream replays use the
rule-based agents (no LLM), so the LLM is called only to correct.

Resumable: one JSON line per finished item in data/eval/results/
eval_v1_llm_corrector.jsonl; reruns skip finished items. Gemini calls go
through `PacedClient` (calls per minute + retries on 429 / 503 / timeouts).

Only real corrections are saved: an item where an LLM call failed inside a
correction (the provider, not the model) is not written and is retried on
the next run; a daily-quota stop (`QuotaExhausted`) ends the run at once.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Callable, Optional

from evaluation.llm_subset import StopRun
from evaluation.metrics import evaluate, evaluate_llm_records

RESULTS_DIR = Path(__file__).resolve().parents[1] / "data" / "eval" / "results"
DEFAULT_LLM_CORRECTOR_PATH = RESULTS_DIR / "eval_v1_llm_corrector.jsonl"
# CT-4.4.1: the same corrector with prompt v2, re-run on the v1 misses, the
# runs with shared blame and a fixed control group of v1 hits
DEFAULT_REFINED_PATH = RESULTS_DIR / "eval_v1_llm_corrector_v2.jsonl"
CONTROL = 12
PER_TYPE = 6
MULTI = 8
NOT_FAILED = 8


def _spread(name: str) -> str:
    return hashlib.sha1(("llm-corrector:" + name).encode()).hexdigest()


def select_sample(items: list, llm_records: list) -> tuple[list, list]:
    """-> (dataset items, LLM-subset records) to run with the LLM corrector."""
    test = [i for i in items if i.split == "test"]
    pick = lambda pool, n: sorted(pool, key=lambda i: _spread(i.name))[:n]  # noqa: E731
    chosen = []
    singles = [i for i in test if i.kind == "single" and i.status == "labelled"]
    for t in sorted({i.faults[0]["failure_type"] for i in singles}):
        chosen += pick([i for i in singles if i.faults[0]["failure_type"] == t], PER_TYPE)
    multi = [i for i in test if i.kind == "multi" and i.status == "labelled"]
    chosen += pick([i for i in multi if i.expected_verdict == "joint_cause"], MULTI // 2)
    chosen += pick([i for i in multi if i.expected_verdict != "joint_cause"], MULTI - MULTI // 2)
    ok = [i for i in test if i.expected_verdict == "not_failed"]
    chosen += pick([i for i in ok if i.kind == "golden"], NOT_FAILED // 2)
    chosen += pick([i for i in ok if i.kind != "golden"], NOT_FAILED - NOT_FAILED // 2)
    chosen += sorted((i for i in items if i.kind == "organic"), key=lambda i: i.name)
    records = [r for r in llm_records if r.get("status") == "labelled" and r.get("expected_verdict") != "not_failed"]
    return chosen, records


def key_of(r: dict) -> tuple:
    return (r.get("source", "deterministic"), r["name"])


def classify_v1(r: dict) -> str:
    """miss | shared | hit | ok (right answer, no blame) for a stored result."""
    if r["expected_verdict"] == "not_failed":
        return "ok"
    if r.get("primary") not in r["expected_roots"]:
        return "miss"
    return "shared" if len(r["root_causes"]) > len(r["expected_roots"]) else "hit"


def refined_targets(previous: list[dict], control: int = CONTROL) -> dict:
    """{key: group} for the CT-4.4.1 re-run: every v1 miss, every run with
    shared blame, and `control` v1 hits (fixed by hash, both sources)."""
    out = {key_of(r): classify_v1(r) for r in previous if classify_v1(r) in ("miss", "shared")}
    hits = sorted((r for r in previous if classify_v1(r) == "hit"), key=lambda r: _spread("control:" + r["name"]))
    by_source: dict = {}
    for r in hits:
        by_source.setdefault(r.get("source", "deterministic"), []).append(r)
    picked = []
    while len(picked) < control and any(by_source.values()):
        for src in sorted(by_source):
            if by_source[src] and len(picked) < control:
                picked.append(by_source[src].pop(0))
    out.update({key_of(r): "control" for r in picked})
    return out


def load_results(path: Path = DEFAULT_LLM_CORRECTOR_PATH) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def run_llm_corrector(items: list, llm_records: list, client, path: Path = DEFAULT_LLM_CORRECTOR_PATH, *,
                      limit: Optional[int] = None, log: Callable = print, corrector_factory: Optional[Callable] = None,
                      only: Optional[set] = None) -> dict:
    """Run the sample (or the keys in `only`), appending one result per finished item. -> counts."""
    chosen, records = select_sample(items, llm_records)
    if only is not None:
        chosen = [i for i in chosen if ("deterministic", i.name) in only]
        records = [r for r in records if ("llm_trace", r["name"]) in only]
    # keyed by source AND name: an LLM-agent trace can share its name with the
    # dataset item it was generated from, and both are in the sample
    done = {(r.get("source", "deterministic"), r["name"]) for r in load_results(path)}
    todo = [("item", i) for i in chosen if ("deterministic", i.name) not in done] \
        + [("llm", r) for r in records if ("llm_trace", r["name"]) not in done]
    if limit is not None:
        todo = todo[:limit]
    log(f"LLM corrector: {len(chosen) + len(records)} selected, {len(done)} already done, {len(todo)} to run")
    if corrector_factory is None:
        from causal_engine.llm_corrector import LLMCorrector

        corrector_factory = lambda: LLMCorrector(client)  # noqa: E731
    corrector = corrector_factory()
    path.parent.mkdir(parents=True, exist_ok=True)
    counts = {"done": 0, "errors": 0}
    for n, (kind, obj) in enumerate(todo, 1):
        started = time.monotonic()
        name = obj.name if kind == "item" else obj["name"]
        try:
            res = evaluate([obj], corrector)[0] if kind == "item" else evaluate_llm_records([obj], corrector)[0]
        except StopRun as exc:
            log(f"[{n}/{len(todo)}] {name}  STOPPED: {exc}")
            log("Nothing was saved for this item. Fix the cause (quota reset / key), then rerun; it resumes here.")
            counts["stopped_quota"] = 1
            break
        except Exception as exc:  # noqa: BLE001 - report, keep going
            counts["errors"] += 1
            log(f"[{n}/{len(todo)}] {obj.name if kind == 'item' else obj['name']}  ERROR {exc!r}")
            if counts["errors"] >= 3:
                log("stopping after 3 errors; rerun to resume")
                break
            continue
        if res.provider_errors:
            counts["errors"] += 1
            log(f"[{n}/{len(todo)}] {name}  NOT SAVED: an LLM call failed inside a correction "
                f"({res.provider_errors[0][:120]}); retried on the next run")
            if counts["errors"] >= 3:
                log("stopping after 3 errors; rerun to resume")
                break
            continue
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(res.to_dict(), sort_keys=True, default=str) + "\n")
        counts["done"] += 1
        hit = "ok" if res.primary in res.expected_roots or (not res.expected_roots and res.verdict == "not_failed") \
            else "MISS"
        log(f"[{n}/{len(todo)}] {res.name}  {res.verdict} {'+'.join(res.root_causes) or '-'}  {hit}  "
            f"{res.n_corrections} corrections  {time.monotonic() - started:.1f}s")
    return counts
