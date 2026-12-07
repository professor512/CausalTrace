"""
Per-node features for the failure classifier — CausalTrace (CT-3.1.3)

    rows = node_features(trace_dict, report_dict)   # one dict per recorded node
    X    = to_matrix(rows)                          # FEATURE_NAMES order, NaN = missing

Inputs are exactly what the system stores for a replayed run (architecture
§5: the classifier reads causal-engine output, not raw instrumentation):

    trace_dict   persistence.load_trace_dict() / Trace.to_dict()
    report_dict  BlameReport.to_dict(), as stored in replay_batches.report

Feature groups (prefix = group):

    role_*      which agent the node is, and where it sits in the DAG
    causal_*    the node's blame evidence: blame, sufficiency, rank, fixes,
                breaks, influence, verdict, ties
    diff_*      the node's actual output vs the corrector's corrected output:
                how many leaves changed, and HOW (value vs JSON type, null
                appearing/disappearing, numeric strings), and WHICH output
                fields changed (one flag per field in any agent's schema)
    final_*     the run's final answer vs the counterfactual final answer
                after correcting this node
    out_*       properties of the node's own output that need no corrector:
                tool errors and their kind, fallback flags, nulls, negative
                "can't help" responses, retrieval match quality
    io_*        output vs input consistency: ids not grounded in the input,
                tool arguments that contradict the input, shared keys whose
                value changed, input fields the output ignores

Leakage rule: fault-injection hooks (`force_*`, `truncate_fields`,
`drop_context_fields`) are removed from every node input before anything is
computed (`clean_input`). A real failure has no hook, so a model that read
them would be useless outside the toy pipeline. tests/test_failure_features.py
checks the features are identical with and without the hook keys.

Deterministic: no timestamps, latencies, UUIDs or token counts.
"""
from __future__ import annotations

import math
import re
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from stage_inputs import ALL_INJECTION_KEYS  # noqa: E402

ROLES = ("planner", "retriever", "tool_caller", "critic", "executor")
VERDICTS = ("root_cause", "joint_cause", "unattributed", "inconclusive", "not_failed")
_MISSING = object()

# Every top-level output field of the five agents (their output schemas), plus
# the tool-argument leaves. Kept as a literal so feature names never shift
# silently; tests/test_failure_features.py checks it covers role_schemas().
OUTPUT_FIELDS = (
    "args", "category", "confirmation", "days_since_order", "decision", "error",
    "match_score", "matched_keywords", "needs_order_lookup", "needs_policy_lookup", "order_id",
    "policy_id", "policy_text", "query_type", "raw_query", "reasoning", "response_text", "result",
    "return_window_days", "tool_name", "used_fallback",
)
ARG_FIELDS = ("args.amount", "args.order_id")
FINAL_FIELDS = ("response_text", "confirmation", "decision", "query_type", "order_id")

_NEGATIVE_TEXT = re.compile(
    r"couldn't find|could not find|unable to|don't have|do not have|weren't able|not able to|sorry",
    re.I,
)
_TYPE_ERROR = re.compile(r"expected .*(numeric|number|int|float|string)|type|schema|invalid", re.I)
_NOT_FOUND = re.compile(r"no such|not found|unknown|does not exist", re.I)
_NUMERIC_STRING = re.compile(r"\d+[.,]\d+|[$€£]|\busd\b|dollar", re.I)


def _feature_names() -> tuple:
    names = [f"role_is_{r}" for r in ROLES]
    names += ["role_position", "role_n_nodes", "role_n_downstream", "role_is_last", "role_n_skipped_stages"]
    names += [
        "causal_blame", "causal_sufficiency", "causal_is_rank1", "causal_rank", "causal_is_primary",
        "causal_fixes", "causal_breaks", "causal_valid_trials", "causal_changed", "causal_influence",
        "causal_correction_failed", "causal_outcome_after", "causal_n_contributors", "causal_tie",
    ]
    names += [f"causal_verdict_{v}" for v in VERDICTS]
    names += [
        "diff_available", "diff_n_changes", "diff_n_value_changes", "diff_n_type_changes",
        "diff_n_str_to_number", "diff_n_null_to_value", "diff_n_value_to_null",
    ]
    names += [f"diff_field_{f}" for f in OUTPUT_FIELDS + ARG_FIELDS]
    names += ["final_available", "final_n_changes"] + [f"final_changed_{f}" for f in FINAL_FIELDS]
    names += ["final_confirmation_appears", "final_negative_to_positive"]
    names += [
        "out_null_fraction", "out_has_error", "out_error_not_found", "out_error_type",
        "out_used_fallback", "out_negative_text", "out_n_numeric_strings", "out_n_bool_args",
        "out_match_score", "out_n_matched_keywords", "out_match_score_delta",
    ]
    names += [
        "io_n_ungrounded_ids", "io_n_arg_contradictions", "io_n_shared_key_changes",
        "io_n_input_fields_ignored", "io_input_null_fraction",
        # v2 (CT-4.4.2): renders a different decision than the one it received.
        # The signature of a forced decision; without it, a forced decision that
        # arrives without order data (two-fault runs) looked like truncation.
        "io_decision_overridden",
    ]
    return tuple(names)


FEATURE_NAMES = _feature_names()


# ---------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------
def clean_input(input_data: Mapping[str, Any]) -> dict:
    """The node input with every fault-injection hook removed."""
    return {k: v for k, v in (input_data or {}).items() if k not in ALL_INJECTION_KEYS}


def _jtype(v) -> str:
    if v is None or v is _MISSING:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    return "object"


def _scalars(obj, out: set, depth: int = 0) -> set:
    """Every scalar value (stringified) anywhere in `obj` (depth-limited)."""
    if depth > 4:
        return out
    if isinstance(obj, Mapping):
        for v in obj.values():
            _scalars(v, out, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            _scalars(v, out, depth + 1)
    elif obj is not None and not isinstance(obj, bool):
        out.add(str(obj))
    return out


def _id_leaves(output: Mapping) -> list:
    """(path, value) for every identifier-like output leaf (`*_id`), one level deep."""
    leaves = []
    for k, v in output.items():
        if isinstance(v, Mapping) and k in ("args",):
            leaves += [(f"{k}.{sk}", sv) for sk, sv in v.items() if sk.endswith("_id")]
        elif k.endswith("_id") and v is not None and not isinstance(v, (dict, list)):
            leaves.append((k, v))
    return leaves


def _diff(actual: Mapping, corrected: Mapping) -> dict:
    """Leaf-level diff of two outputs, one nested level for dict-valued keys."""
    stats = dict(n=0, value=0, type=0, str_to_number=0, null_to_value=0, value_to_null=0)
    fields: set = set()

    def leaf(path, top, va, vc):
        if va == vc and _jtype(va) == _jtype(vc):
            return
        stats["n"] += 1
        fields.add(top)
        if path in ARG_FIELDS:
            fields.add(path)
        ta, tc = _jtype(va), _jtype(vc)
        if ta == "null" and tc != "null":
            stats["null_to_value"] += 1
        elif tc == "null" and ta != "null":
            stats["value_to_null"] += 1
        elif ta != tc:
            stats["type"] += 1
            if ta in ("string", "boolean") and tc == "number":
                stats["str_to_number"] += 1
        else:
            stats["value"] += 1

    for key in sorted(set(actual) | set(corrected)):
        va, vc = actual.get(key, _MISSING), corrected.get(key, _MISSING)
        if isinstance(va, Mapping) and isinstance(vc, Mapping):
            for sk in sorted(set(va) | set(vc)):
                leaf(f"{key}.{sk}", key, va.get(sk, _MISSING), vc.get(sk, _MISSING))
        else:
            leaf(key, key, va, vc)
    return {"stats": stats, "fields": fields}


def _nan() -> float:
    return float("nan")


def _b(x) -> float:
    return 1.0 if x else 0.0


# ---------------------------------------------------------------------
# the extractor
# ---------------------------------------------------------------------
def node_features(trace: Mapping[str, Any], report: Mapping[str, Any]) -> list[dict]:
    """One feature dict per node recorded in `trace`, pipeline order.

    Each dict holds every name in FEATURE_NAMES (NaN where a feature does not
    apply), plus the bookkeeping keys `node_id`, `agent_role`, `blame`."""
    nodes = sorted(trace["nodes"], key=lambda n: n.get("sequence_index", ROLES.index(n["agent_role"])))
    by_id = {n["node_id"]: n for n in report.get("nodes", [])}
    executor = next((n for n in nodes if n["agent_role"] == "executor"), None)
    original_final = executor["output"] if executor else {}
    verdict = report.get("verdict")
    n_nodes = len(nodes)
    contributors = report.get("contributors") or []
    primary = report.get("primary_root_cause")

    rows = []
    for pos, node in enumerate(nodes):
        role = node["agent_role"]
        out = node.get("output") or {}
        inp = clean_input(node.get("input"))
        nb = by_id.get(node["node_id"], {})
        f: dict[str, float] = {name: _nan() for name in FEATURE_NAMES}

        # ---- role / structure
        for r in ROLES:
            f[f"role_is_{r}"] = _b(role == r)
        f["role_position"] = pos / max(1, n_nodes - 1)
        f["role_n_nodes"] = n_nodes
        f["role_n_downstream"] = n_nodes - pos - 1
        f["role_is_last"] = _b(pos == n_nodes - 1)
        f["role_n_skipped_stages"] = len(ROLES) - n_nodes

        # ---- causal evidence
        rank = nb.get("rank")
        f["causal_blame"] = float(nb.get("blame", 0.0))
        f["causal_sufficiency"] = float(nb.get("sufficiency", 0.0))
        f["causal_is_rank1"] = _b(rank == 1)
        f["causal_rank"] = float(rank) if rank is not None else 0.0
        f["causal_is_primary"] = _b(primary == role)
        f["causal_fixes"] = float(nb.get("fixes", 0))
        f["causal_breaks"] = float(nb.get("breaks", 0))
        f["causal_valid_trials"] = float(nb.get("valid_trials", 0))
        f["causal_changed"] = _b(nb.get("changed"))
        f["causal_influence"] = float(nb.get("influence", 0.0))
        f["causal_correction_failed"] = _b(nb.get("correction_failed"))
        oa = nb.get("outcome_after_intervention")
        f["causal_outcome_after"] = _nan() if oa is None else _b(oa)
        f["causal_n_contributors"] = float(len(contributors))
        f["causal_tie"] = _b(report.get("tie"))
        for v in VERDICTS:
            f[f"causal_verdict_{v}"] = _b(verdict == v)

        # ---- actual vs corrected output
        corrected = nb.get("corrected_output")
        f["diff_available"] = _b(corrected is not None)
        if corrected is not None:
            d = _diff(out, corrected)
            s = d["stats"]
            f["diff_n_changes"] = s["n"]
            f["diff_n_value_changes"] = s["value"]
            f["diff_n_type_changes"] = s["type"]
            f["diff_n_str_to_number"] = s["str_to_number"]
            f["diff_n_null_to_value"] = s["null_to_value"]
            f["diff_n_value_to_null"] = s["value_to_null"]
            for fld in OUTPUT_FIELDS + ARG_FIELDS:
                f[f"diff_field_{fld}"] = _b(fld in d["fields"])

        # ---- final answer vs counterfactual final answer
        replayed = nb.get("replayed_final_output")
        f["final_available"] = _b(replayed is not None)
        if replayed is not None:
            changed = [k for k in sorted(set(original_final) | set(replayed))
                       if original_final.get(k) != replayed.get(k)]
            f["final_n_changes"] = len(changed)
            for fld in FINAL_FIELDS:
                f[f"final_changed_{fld}"] = _b(fld in changed)
            f["final_confirmation_appears"] = _b(
                original_final.get("confirmation") is None and replayed.get("confirmation") is not None)
            neg_before = bool(_NEGATIVE_TEXT.search(str(original_final.get("response_text") or "")))
            neg_after = bool(_NEGATIVE_TEXT.search(str(replayed.get("response_text") or "")))
            f["final_negative_to_positive"] = _b(neg_before and not neg_after)

        # ---- the node's own output (no corrector needed)
        values = list(out.values())
        f["out_null_fraction"] = sum(v is None for v in values) / len(values) if values else 0.0
        err = out.get("error")
        f["out_has_error"] = _b(err)
        f["out_error_not_found"] = _b(err and _NOT_FOUND.search(str(err)))
        f["out_error_type"] = _b(err and _TYPE_ERROR.search(str(err)))
        f["out_used_fallback"] = _b(any(isinstance(v, bool) and v and "fallback" in k for k, v in out.items()))
        f["out_negative_text"] = _b(_NEGATIVE_TEXT.search(str(out.get("response_text") or "")))
        args = out.get("args") if isinstance(out.get("args"), Mapping) else {}
        f["out_n_numeric_strings"] = float(sum(
            isinstance(v, str) and bool(_NUMERIC_STRING.search(v)) for v in args.values()))
        f["out_n_bool_args"] = float(sum(isinstance(v, bool) for v in args.values()))
        if "match_score" in out:
            f["out_match_score"] = float(out.get("match_score") or 0.0)
            f["out_n_matched_keywords"] = float(len(out.get("matched_keywords") or []))
            if corrected is not None and "match_score" in corrected:
                f["out_match_score_delta"] = float(corrected.get("match_score") or 0.0) - f["out_match_score"]

        # ---- output vs input consistency
        in_scalars = _scalars(inp, set())
        query_text = str(inp.get("raw_query") or inp.get("query") or "")
        f["io_n_ungrounded_ids"] = float(sum(
            str(v) not in in_scalars and str(v) not in query_text for _, v in _id_leaves(out)))
        f["io_n_arg_contradictions"] = float(sum(
            k in inp and inp[k] is not None and inp[k] != v for k, v in args.items()))
        shared = [k for k in out if k in inp and k != "raw_query"]
        f["io_n_shared_key_changes"] = float(sum(out[k] != inp[k] for k in shared))
        # input fields carrying information the output then reports as missing
        ignored = 0
        if f["out_negative_text"] or f["out_used_fallback"]:
            ignored = sum(inp.get(k) is not None for k in ("policy_text", "tool_result", "decision"))
        f["io_n_input_fields_ignored"] = float(ignored)
        in_values = list(inp.values())
        f["io_input_null_fraction"] = sum(v is None for v in in_values) / len(in_values) if in_values else 0.0
        f["io_decision_overridden"] = _b(inp.get("decision") is not None and out.get("decision") is not None
                                         and inp.get("decision") != out.get("decision"))

        rows.append({"node_id": node["node_id"], "agent_role": role,
                     "blame": f["causal_blame"], "features": f})
    return rows


def to_vector(features: Mapping[str, float], names: Iterable[str] = FEATURE_NAMES) -> list:
    out = []
    for n in names:
        v = features.get(n)
        out.append(float("nan") if v is None else float(v))
    return out


def to_matrix(feature_dicts: Iterable[Mapping[str, float]], names: Iterable[str] = FEATURE_NAMES):
    import numpy as np

    names = tuple(names)
    return np.array([to_vector(fd, names) for fd in feature_dicts], dtype=float).reshape(-1, len(names))


def snapshot(features: Mapping[str, float]) -> dict:
    """JSON-safe copy (NaN -> None) for classification_results.features_snapshot."""
    return {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in features.items()}


def from_snapshot(snap: Mapping[str, Optional[float]]) -> dict:
    return {k: (float("nan") if v is None else float(v)) for k, v in snap.items()}


__all__ = ["FEATURE_NAMES", "OUTPUT_FIELDS", "clean_input", "from_snapshot", "node_features",
           "snapshot", "to_matrix", "to_vector"]
