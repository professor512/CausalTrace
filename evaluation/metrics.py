"""
Evaluation metrics — CausalTrace (CT-4.3.1, 4.3.2, 4.3.4, 4.3.5)

    results = evaluate(items)                 # run CausalTrace on every item
    report  = summarize(results)              # every metric, as one dict
    render_markdown(report)                   # docs/results/eval_v1_metrics.md

Each item of the held-out dataset (`evaluation.dataset`, CT-4.2) is run the
way the product runs it: execute the pipeline, `score_trace` with a
corrector, tag blamed nodes with the failure classifier. Items of the
LLM-agent subset use their RECORDED trace (LLM runs are not reproducible).
The result is compared with the item's ground truth, which never came from
CausalTrace.

Metrics (each rate with a 95 % Wilson interval):

  4.3.1 attribution   on items whose answer is wrong: top-1 (primary root
                      cause is a true root), exact (the blamed set AND the
                      verdict match), plus verdict accuracy on every item and
                      the false-positive rate on items whose answer is right
                      (golden + masked: blaming anyone there is a false alarm)
  4.3.2 classifier    per-class precision / recall / F1 and macro-F1 of the
                      predicted failure type on the true root, given the root
                      was found (conditional) and end to end; split by
                      whether the fault value was seen in training
  4.3.4 cost          wall time, corrections and replays per run (+ tokens
                      for the LLM corrector)
  4.3.5 baselines     the same top-1 for naive attributions given the same
                      information (the trace, and that the answer was wrong):
                      last agent, first agent, a uniformly random agent
                      (expected value), the most common root role (learned on
                      `dev`), and a log heuristic (the first agent whose
                      output shows an error, fallback or empty result)
"""
from __future__ import annotations

import math
import statistics
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Iterable, Optional

from causal_engine.blame import score_trace
from causal_engine.cases import run_case
from causal_engine.intervention import ReferenceCorrector
from classifier.taxonomy import FAILURE_TYPES
from classifier.tagging import tag_report

FAILED = ("root_cause", "joint_cause")
BASELINES = ("last_agent", "first_agent", "random_agent", "majority_role", "log_heuristic")


# ---------------------------------------------------------------------
# running
# ---------------------------------------------------------------------
@dataclass
class ItemResult:
    name: str
    source: str                      # deterministic | llm_trace
    kind: str
    split: str
    intent: str
    hook: Optional[str]
    seen_value: Optional[bool]
    expected_verdict: str
    expected_roots: list
    expected_failure_types: dict
    verdict: str
    root_causes: list
    primary: Optional[str]
    blame: dict                      # role -> blame
    predicted_types: dict            # role -> [type, confidence] (blamed nodes)
    roles: list                      # agents in the trace, pipeline order
    seconds: float
    n_corrections: int
    n_replays: int
    token_usage: Optional[dict]
    corrector: str
    outputs: dict = field(default_factory=dict)  # role -> output (for the log heuristic)
    provider_errors: list = field(default_factory=list)  # LLM-call failures inside corrections (LLM corrector)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("outputs")
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "ItemResult":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


def _score(trace: dict, case: dict, corrector, llm_client=None):
    started = time.perf_counter()
    report = score_trace(trace, corrector, case, llm_client=llm_client)
    tag_report(report, trace)
    return report, time.perf_counter() - started


def _result(name, source, kind, split, intent, faults, exp, trace, report, seconds, corrector_name) -> ItemResult:
    d = report.to_dict()
    nodes = sorted(trace["nodes"], key=lambda n: n["sequence_index"])
    return ItemResult(
        name=name, source=source, kind=kind, split=split, intent=intent,
        hook=faults[0]["hook"] if len(faults) == 1 else ("+".join(f["hook"] for f in faults) if faults else None),
        seen_value=faults[0]["seen_value"] if len(faults) == 1 else None,
        expected_verdict=exp["verdict"], expected_roots=list(exp["roots"]),
        expected_failure_types=dict(exp["types"]),
        verdict=d["verdict"], root_causes=list(d["root_causes"]), primary=d["primary_root_cause"],
        blame={n["agent_role"]: n["blame"] for n in d["nodes"]},
        predicted_types={n["agent_role"]: [n["predicted_failure_type"], n["failure_type_confidence"]]
                         for n in d["nodes"] if n.get("predicted_failure_type")},
        roles=[n["agent_role"] for n in nodes], seconds=seconds,
        n_corrections=d["cost"]["n_corrections"], n_replays=d["cost"]["n_replays"],
        token_usage=d["cost"]["token_usage"], corrector=d["corrector"],
        outputs={n["agent_role"]: n.get("output") for n in nodes},
        provider_errors=[e for e in [*(e for n in d["nodes"] for e in (n.get("errors") or [])),
                                     *(st.get("error") or "" for st in ((d.get("joint") or {}).get("steps") or []))]
                         if "LLM call failed" in e],
    )


def evaluate(items: Iterable, corrector=None, *, llm_client=None, progress: Optional[Callable] = None) -> list[ItemResult]:
    """CausalTrace on deterministic dataset items (evaluation.dataset.EvalItem)."""
    corrector = corrector or ReferenceCorrector()
    out = []
    items = list(items)
    for n, item in enumerate(items, 1):
        case = item.as_test_case()
        trace = run_case(case)[0].to_dict()
        report, seconds = _score(trace, case, corrector, llm_client)
        exp = {"verdict": item.expected_verdict, "roots": item.expected_roots, "types": item.expected_failure_types}
        out.append(_result(item.name, "deterministic", item.kind, item.split, item.intent, item.faults, exp,
                           trace, report, seconds, getattr(corrector, "strategy", "?")))
        if progress:
            progress(n, len(items), out[-1])
    return out


def evaluate_llm_records(records: Iterable[dict], corrector=None, *, llm_client=None) -> list[ItemResult]:
    """CausalTrace on the recorded traces of the LLM-agent subset (labelled items only)."""
    corrector = corrector or ReferenceCorrector()
    out = []
    for r in records:
        if r.get("status") != "labelled" or not r.get("trace"):
            continue
        case = {"name": r["name"], "query": r["query"],
                "pipeline_kwargs": {f["key"]: f["value"] for f in r["faults"]},
                "correctness_check_type": r["correctness_check_type"],
                "correctness_check_spec": r["correctness_check_spec"]}
        report, seconds = _score(r["trace"], case, corrector, llm_client)
        exp = {"verdict": r["expected_verdict"], "roots": r["expected_roots"], "types": r["expected_failure_types"]}
        out.append(_result(r["name"], "llm_trace", r["kind"], r["split"], r["intent"], r["faults"], exp,
                           r["trace"], report, seconds, getattr(corrector, "strategy", "?")))
    return out


# ---------------------------------------------------------------------
# baselines (CT-4.3.5): same information as CausalTrace (trace + "the answer is wrong")
# ---------------------------------------------------------------------
_NEGATIVE = ("couldn't find", "could not find", "unable to", "not found", "sorry", "no such")


def _shows_error(role: str, output: Any) -> bool:
    if not isinstance(output, dict):
        return False
    if output.get("error") or output.get("used_fallback") is True:
        return True
    if role == "tool_caller" and output.get("result") is None:
        return True
    if output.get("decision") in ("unable_to_evaluate", "refund_mismatch"):
        return True
    text = str(output.get("response_text") or output.get("reasoning") or "").lower()
    return any(k in text for k in _NEGATIVE)


def baseline_prediction(name: str, r: ItemResult, majority: Optional[str] = None) -> Any:
    """Predicted root role (or, for random_agent, the probability of a hit)."""
    if not r.roles:
        return None
    if name == "last_agent":
        return r.roles[-1]
    if name == "first_agent":
        return r.roles[0]
    if name == "random_agent":
        return sum(1 for role in r.roles if role in r.expected_roots) / len(r.roles)
    if name == "majority_role":
        return majority if majority in r.roles else r.roles[-1]
    if name == "log_heuristic":
        return next((role for role in r.roles if _shows_error(role, r.outputs.get(role))), r.roles[-1])
    raise ValueError(name)


def majority_role(results: list[ItemResult]) -> Optional[str]:
    """The most common true root role among failed `dev` items (the only tuning data)."""
    c = Counter(role for r in results if r.split == "dev" and r.expected_verdict in FAILED for role in r.expected_roots)
    return c.most_common(1)[0][0] if c else None


# ---------------------------------------------------------------------
# aggregation
# ---------------------------------------------------------------------
def wilson(k: float, n: int, z: float = 1.96) -> dict:
    if n == 0:
        return {"k": k, "n": 0, "rate": None, "lo": None, "hi": None}
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return {"k": k, "n": n, "rate": p, "lo": max(0.0, centre - half), "hi": min(1.0, centre + half)}


def is_top1(r: ItemResult) -> bool:
    return r.primary is not None and r.primary in r.expected_roots


def is_exact(r: ItemResult) -> bool:
    return r.verdict == r.expected_verdict and sorted(r.root_causes) == sorted(r.expected_roots)


def attribution(results: list[ItemResult]) -> dict:
    failed = [r for r in results if r.expected_verdict in FAILED]
    ok = [r for r in results if r.expected_verdict == "not_failed"]
    verdicts = Counter((r.expected_verdict, r.verdict) for r in results)
    return {
        "failed_items": len(failed),
        "top1": wilson(sum(map(is_top1, failed)), len(failed)),
        "exact": wilson(sum(map(is_exact, failed)), len(failed)),
        "verdict_accuracy": wilson(sum(r.verdict == r.expected_verdict for r in results), len(results)),
        "false_positive": wilson(sum(r.verdict != "not_failed" for r in ok), len(ok)),
        "joint_recall": wilson(sum(r.verdict == "joint_cause" and is_exact(r) for r in failed
                                   if r.expected_verdict == "joint_cause"),
                               sum(r.expected_verdict == "joint_cause" for r in failed)),
        "no_attribution": sum(r.verdict in ("unattributed", "inconclusive") for r in failed),
        "verdict_confusion": {f"{e} -> {p}": n for (e, p), n in sorted(verdicts.items())},
    }


def breakdown(results: list[ItemResult], key: Callable[[ItemResult], Any]) -> dict:
    groups: dict[Any, list] = {}
    for r in results:
        if r.expected_verdict in FAILED:
            groups.setdefault(key(r), []).append(r)
    return {str(k): {"top1": wilson(sum(map(is_top1, v)), len(v)), "exact": wilson(sum(map(is_exact, v)), len(v))}
            for k, v in sorted(groups.items(), key=lambda kv: str(kv[0]))}


def classifier_metrics(results: list[ItemResult]) -> dict:
    """Predicted failure type on each true root: conditional on the root
    being blamed, and end to end (a missed root counts as a wrong type)."""
    pairs_cond, pairs_e2e = [], []
    for r in results:
        for role, true_type in r.expected_failure_types.items():
            pred = (r.predicted_types.get(role) or [None, None])[0]
            seen = r.seen_value
            pairs_e2e.append((true_type, pred, seen))
            if pred is not None:
                pairs_cond.append((true_type, pred, seen))

    def scores(pairs):
        classes = [t for t in FAILURE_TYPES if any(p[0] == t or p[1] == t for p in pairs)]
        per = {}
        for t in classes:
            tp = sum(1 for a, b, _ in pairs if a == t and b == t)
            fp = sum(1 for a, b, _ in pairs if a != t and b == t)
            fn = sum(1 for a, b, _ in pairs if a == t and b != t)
            prec = tp / (tp + fp) if tp + fp else None
            rec = tp / (tp + fn) if tp + fn else None
            f1 = 2 * prec * rec / (prec + rec) if prec and rec else 0.0
            per[t] = {"precision": prec, "recall": rec, "f1": f1, "support": tp + fn}
        supported = [v["f1"] for v in per.values() if v["support"]]
        return {"n": len(pairs), "accuracy": wilson(sum(a == b for a, b, _ in pairs), len(pairs)),
                "macro_f1": sum(supported) / len(supported) if supported else None, "per_class": per,
                "confusion": {f"{a} -> {b}": n for (a, b), n in sorted(Counter((a, str(b)) for a, b, _ in pairs).items())}}

    return {
        "conditional": scores(pairs_cond),
        "end_to_end": scores(pairs_e2e),
        "conditional_seen_value": scores([p for p in pairs_cond if p[2] is True]),
        "conditional_unseen_value": scores([p for p in pairs_cond if p[2] is False]),
    }


def baseline_metrics(results: list[ItemResult], maj: Optional[str]) -> dict:
    """Top-1 of CausalTrace and each baseline on `results` (the evaluated
    split); `maj` is the majority role learned on `dev` only."""
    failed = [r for r in results if r.expected_verdict in FAILED]
    out = {"causaltrace": wilson(sum(map(is_top1, failed)), len(failed))}
    for name in BASELINES:
        if name == "random_agent":
            out[name] = wilson(sum(baseline_prediction(name, r) for r in failed), len(failed))
        else:
            out[name] = wilson(sum(baseline_prediction(name, r, maj) in r.expected_roots for r in failed), len(failed))
    out["majority_role_learned"] = maj
    # paired comparison with the best baseline: items one gets right and the other doesn't
    best = max((b for b in BASELINES if b != "random_agent"), key=lambda b: out[b]["rate"] or 0)
    only_ct = sum(is_top1(r) and baseline_prediction(best, r, maj) not in r.expected_roots for r in failed)
    only_b = sum(not is_top1(r) and baseline_prediction(best, r, maj) in r.expected_roots for r in failed)
    out["vs_best"] = {"baseline": best, "causaltrace_only": only_ct, "baseline_only": only_b,
                      "mcnemar_p": mcnemar_p(only_ct, only_b)}
    return out


def mcnemar_p(b: int, c: int) -> Optional[float]:
    """Exact two-sided McNemar test (binomial on the discordant pairs)."""
    n = b + c
    if n == 0:
        return None
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def cost_metrics(results: list[ItemResult]) -> dict:
    if not results:
        return {}
    secs = sorted(r.seconds for r in results)
    q = lambda p: secs[min(len(secs) - 1, int(p * len(secs)))]  # noqa: E731
    tokens = [sum((r.token_usage or {}).get(k, 0) or 0 for k in ("total_tokens",)) for r in results]
    by_len: dict[int, list] = {}
    for r in results:
        by_len.setdefault(len(r.roles), []).append(r)
    return {
        "runs": len(results),
        "seconds_mean": statistics.fmean(secs), "seconds_median": q(0.5), "seconds_p95": q(0.95),
        "seconds_max": secs[-1],
        "corrections_mean": statistics.fmean(r.n_corrections for r in results),
        "replays_mean": statistics.fmean(r.n_replays for r in results),
        "corrections_max": max(r.n_corrections for r in results),
        "tokens_total": sum(tokens), "tokens_mean": statistics.fmean(tokens),
        "by_trace_length": {str(k): {"runs": len(v), "corrections_mean": statistics.fmean(r.n_corrections for r in v),
                                     "seconds_mean": statistics.fmean(r.seconds for r in v)}
                            for k, v in sorted(by_len.items())},
    }


def _without_timings(cost: dict) -> dict:
    cost = {k: v for k, v in cost.items() if not k.startswith("seconds")}
    cost["by_trace_length"] = {k: {kk: vv for kk, vv in v.items() if not kk.startswith("seconds")}
                               for k, v in cost.get("by_trace_length", {}).items()}
    return cost


def summarize(results: list[ItemResult], *, split: str = "test", timings: bool = True) -> dict:
    """`timings=False` drops wall-clock fields from the offline cost section,
    so committed outputs change only when results change."""
    main = [r for r in results if r.split == split and r.kind != "organic" and r.source == "deterministic"]
    return {
        "split": split,
        "attribution": attribution(main),
        "by_kind": breakdown(main, lambda r: r.kind),
        "by_failure_type": breakdown([r for r in main if r.kind == "single"],
                                     lambda r: next(iter(r.expected_failure_types.values()), None)),
        "by_hook": breakdown([r for r in main if r.kind == "single"], lambda r: r.hook),
        "by_seen_value": breakdown([r for r in main if r.kind == "single"],
                                   lambda r: "seen" if r.seen_value else "unseen"),
        "classifier": classifier_metrics([r for r in main if r.expected_verdict in FAILED]),
        "baselines": baseline_metrics(main, majority_role(results)),
        "cost": _without_timings(cost_metrics(main)) if not timings else cost_metrics(main),
        "dev": attribution([r for r in results if r.split == "dev" and r.kind != "organic"
                            and r.source == "deterministic"]),
        "organic": [{"name": r.name, "verdict": r.verdict, "root_causes": r.root_causes} for r in results
                    if r.kind == "organic"],
        "llm_subset": {
            "attribution": attribution([r for r in results if r.source == "llm_trace"]),
            "by_failure_type": breakdown([r for r in results if r.source == "llm_trace" and r.kind == "single"],
                                         lambda r: next(iter(r.expected_failure_types.values()), None)),
            "classifier": classifier_metrics([r for r in results if r.source == "llm_trace"
                                              and r.expected_verdict in FAILED]),
        },
    }
