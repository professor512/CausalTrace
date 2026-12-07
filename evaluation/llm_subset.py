"""
LLM-agent subset of the evaluation dataset (CT-4.2.3)

The deterministic dataset (`evaluation.dataset`) runs the toy agents'
rule-based paths. This subset re-runs a fixed sample of it with the agents
calling Gemini, so the evaluation also covers real model behaviour. LLM runs
are not reproducible, so every run's TRACE is recorded and the CT-4.3
metrics replay the recorded trace, never a fresh run.

    python scripts/build_eval_dataset.py --llm --rpm 10     # needs GEMINI_API_KEY

Selection (deterministic, `test` split only): every organic item, the first
GOLDEN_N golden items, and up to PER_TYPE labelled single-fault items per
failure type (spread by a hash of the name, not alphabetical).

Labels are re-derived under the LLM, the same rules as the deterministic set:

  golden   clean LLM run right -> not_failed; wrong -> `invalid_clean`
  single   clean LLM run wrong -> `invalid_clean` (base not answerable);
           injected run right -> `masked` (not_failed); else root_cause at
           the hooked agent, by construction
  organic  clean LLM run wrong AND forcing the oracle's document at the
           retriever fixes it -> root_cause retriever; clean run right ->
           `not_reproduced` (the LLM retriever doesn't have the bug)
  any      an agent fell back to its rule-based path (LLM error / timeout)
           -> `llm_fallback`: not an LLM run, excluded from LLM metrics

Resumable: items already in the output file are skipped. One progress line
per item. Stops after MAX_CONSECUTIVE_ERRORS failed items in a row.
"""
from __future__ import annotations

import hashlib
import json
import time
import warnings
from pathlib import Path
from typing import Callable, Optional

from causal_engine.cases import run_case
from evaluation.dataset import EvalItem, _true_policy  # noqa: F401  (re-exported for tests)

DEFAULT_LLM_PATH = Path(__file__).resolve().parents[1] / "data" / "eval" / "eval_v1_llm.jsonl"
PER_TYPE = 6
GOLDEN_N = 6
MAX_CONSECUTIVE_ERRORS = 3


def _spread(name: str) -> str:
    return hashlib.sha1(name.encode()).hexdigest()


def select_llm_items(items: list[EvalItem], per_type: int = PER_TYPE, golden_n: int = GOLDEN_N) -> list[EvalItem]:
    test = [i for i in items if i.split == "test"]
    organic = sorted((i for i in test if i.kind == "organic"), key=lambda i: i.name)
    golden = sorted((i for i in test if i.kind == "golden"), key=lambda i: _spread(i.name))[:golden_n]
    singles = []
    types = sorted({i.faults[0]["failure_type"] for i in test if i.kind == "single" and i.status == "labelled"})
    for t in types:
        pool = [i for i in test if i.kind == "single" and i.status == "labelled" and i.faults[0]["failure_type"] == t]
        singles += sorted(pool, key=lambda i: _spread(i.name))[:per_type]
    return organic + golden + singles


def _case(item: EvalItem, kwargs: dict) -> dict:
    return {"query": item.query, "pipeline_kwargs": kwargs, "correctness_check_type": item.correctness_check_type,
            "correctness_check_spec": item.correctness_check_spec}


def run_recorded(item: EvalItem, kwargs: dict, client, run: Callable = run_case) -> dict:
    """One LLM pipeline run: correctness, answer, trace and how many agents fell back."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        trace, result, ok = run(_case(item, kwargs), llm_client=client)
    fallbacks = [str(w.message) for w in caught if "falling back" in str(w.message)]
    out = (result.final_output or {}) if result is not None else {}
    return {"correct": bool(ok), "answer": out.get("response_text"), "fallbacks": fallbacks,
            "trace": trace.to_dict() if hasattr(trace, "to_dict") else trace}


def label_llm_item(item: EvalItem, client, clean_cache: dict, run: Callable = run_case) -> dict:
    rec = {"name": item.name, "group": item.group, "split": item.split, "kind": item.kind, "intent": item.intent,
           "query": item.query, "faults": item.faults, "correctness_check_type": item.correctness_check_type,
           "correctness_check_spec": item.correctness_check_spec, "expected_roots": [],
           "expected_failure_types": {}, "expected_verdict": None}
    if item.group not in clean_cache:
        clean_cache[item.group] = run_recorded(item, {}, client, run)
    clean = clean_cache[item.group]
    rec["clean"] = clean
    if clean["fallbacks"]:
        rec["status"] = "llm_fallback"
        return rec

    if item.kind == "golden":
        rec.update(status="labelled" if clean["correct"] else "invalid_clean",
                   expected_verdict="not_failed" if clean["correct"] else None, trace=clean["trace"])
        return rec
    if item.kind == "organic":
        if clean["correct"]:
            rec["status"] = "not_reproduced"
            return rec
        forced = run_recorded(item, {"force_policy_id": _true_policy_of(item)}, client, run)
        if forced["fallbacks"]:
            rec["status"] = "llm_fallback"
        elif forced["correct"]:
            rec.update(status="labelled", expected_verdict="root_cause", expected_roots=["retriever"],
                       expected_failure_types={"retriever": "stale_retrieval"}, trace=clean["trace"])
        else:
            rec["status"] = "not_fixed_by_oracle_document"
        return rec

    # single fault
    if not clean["correct"]:
        rec["status"] = "invalid_clean"
        return rec
    injected = run_recorded(item, item.pipeline_kwargs, client, run)
    rec["injected"] = {k: v for k, v in injected.items() if k != "trace"}
    rec["trace"] = injected["trace"]
    if injected["fallbacks"]:
        rec["status"] = "llm_fallback"
    elif injected["correct"]:
        rec.update(status="masked", expected_verdict="not_failed")
    else:
        f = item.faults[0]
        rec.update(status="labelled", expected_verdict="root_cause", expected_roots=[f["role"]],
                   expected_failure_types={f["role"]: f["failure_type"]})
    return rec


def _true_policy_of(item: EvalItem) -> str:
    from classifier.scenarios import BaseQuery

    return _true_policy(BaseQuery(item.group, item.intent, item.query, item.order_id, item.category))


def load_done(path: Path) -> dict:
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as fh:
        return {r["name"]: r for r in (json.loads(line) for line in fh if line.strip())}


def generate_llm_subset(items: list[EvalItem], client, path: Path = DEFAULT_LLM_PATH, *, rpm: float = 0.0,
                        limit: Optional[int] = None, run: Callable = run_case, log: Callable = print,
                        sleep: Callable = time.sleep) -> dict:
    """Run the selection, appending one JSON line per finished item. -> counts by status."""
    selection = select_llm_items(items)
    done = load_done(path)
    todo = [i for i in selection if i.name not in done]
    if limit is not None:
        todo = todo[:limit]
    log(f"LLM subset: {len(selection)} selected, {len(done)} already done, {len(todo)} to run")
    path.parent.mkdir(parents=True, exist_ok=True)
    clean_cache = {r["group"]: r["clean"] for r in done.values() if "clean" in r}
    counts: dict[str, int] = {}
    errors_in_row = 0
    for n, item in enumerate(todo, 1):
        if rpm and n > 1:
            sleep(60.0 / rpm)
        started = time.monotonic()
        try:
            rec = label_llm_item(item, client, clean_cache, run)
        except Exception as exc:  # noqa: BLE001 - keep going; report and count
            errors_in_row += 1
            log(f"[{n}/{len(todo)}] {item.name}  ERROR {exc!r}")
            if errors_in_row >= MAX_CONSECUTIVE_ERRORS:
                log(f"stopping: {errors_in_row} errors in a row (is the model reachable?). Rerun to resume.")
                break
            continue
        errors_in_row = 0
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(rec, sort_keys=True, default=str) + "\n")
        counts[rec["status"]] = counts.get(rec["status"], 0) + 1
        log(f"[{n}/{len(todo)}] {item.name}  {rec['status']}  {time.monotonic() - started:.1f}s")
    return counts
