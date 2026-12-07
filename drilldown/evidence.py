"""
Per-agent metadata (CT-4.1.3), the "why was the wrong output picked"
mechanism (CT-4.1.4) and the suggested fix (CT-4.1.6).

Every function reads recorded values only (the node, its upstream nodes, the
corrected output, the blame entry) and returns them as `evidence` next to the
sentence they support, so the dashboard can show where each claim comes from.
The sentences are templates filled with those values; nothing is generated
by a model and nothing is guessed. When no specific check applies, the
mechanism falls back to stating which fields the correction changed.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Optional

from agents.retriever import POLICY_CORPUS, _normalize, _score_doc
from agents.stage_inputs import ALL_INJECTION_KEYS
from classifier.taxonomy import TAXONOMY
from drilldown.diff import json_type


# ---------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------
def fmt(value: Any) -> str:
    """A recorded value as it appears in sentences: strings quoted, JSON otherwise."""
    if isinstance(value, str):
        return f"'{value}'"
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, float) and value.is_integer():
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(fmt(v) for v in value) + "]"
    return str(value)


def ev(label: str, value: Any, source: str) -> dict:
    """One piece of evidence: what it is, its recorded value, where it is recorded."""
    return {"label": label, "value": value, "source": source}


def harness_fields(input_data: Mapping[str, Any]) -> list[dict]:
    """Fault-injection hooks present in a node's recorded input."""
    return [{"field": k, "value": v} for k, v in sorted((input_data or {}).items())
            if k in ALL_INJECTION_KEYS]


def clean_input(input_data: Mapping[str, Any]) -> dict:
    return {k: v for k, v in (input_data or {}).items() if k not in ALL_INJECTION_KEYS}


def _find_value(obj: Any, value: Any, path: str = "input") -> list[str]:
    """Paths in `obj` whose value equals `value` (as strings; depth-limited)."""
    hits: list[str] = []
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            hits += _find_value(v, value, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits += _find_value(v, value, f"{path}[{i}]")
    elif obj is not None and not isinstance(obj, bool) and str(obj) == str(value):
        hits.append(path)
    return hits


def _mentions(text: Any, value: Any) -> bool:
    return isinstance(text, str) and value is not None and str(value) in text


def _changes_at(diff: list[dict], prefix: str) -> list[dict]:
    return [d for d in diff if d["path"] == prefix or d["path"].startswith(prefix + ".")]


# ---------------------------------------------------------------------
# CT-4.1.3 metadata
# ---------------------------------------------------------------------
def document_ranking(query: str) -> list[dict]:
    """How every document in the retriever's corpus scores for `query`, using
    the retriever's own keyword scoring (agents/retriever.py), best first."""
    q = _normalize(query or "")
    rows = []
    for order, doc in enumerate(POLICY_CORPUS):
        score, matched = _score_doc(q, doc)
        rows.append({"policy_id": doc.policy_id, "category": doc.category, "score": score,
                     "matched_keywords": matched, "_order": order})
    rows.sort(key=lambda r: (-r["score"], r["_order"]))
    for r in rows:
        del r["_order"]
    return rows


def metadata(node: Mapping[str, Any], upstream: Mapping[str, Mapping]) -> dict:
    """{facts: [{label, value, hint?}], table?: {title, columns, rows}}"""
    role, inp, out = node["agent_role"], node.get("input") or {}, node.get("output") or {}
    usage = node.get("token_usage") or {}
    facts = [
        {"label": "Step", "value": f"{node.get('sequence_index', 0) + 1} of the run"},
        {"label": "Model", "value": node.get("model_used") or "none (deterministic agent)"},
        {"label": "Latency", "value": f"{node.get('latency_ms') or 0} ms"},
    ]
    if usage:
        facts.append({"label": "Tokens", "value": " / ".join(
            f"{k.replace('_tokens', '')} {v}" for k, v in usage.items() if isinstance(v, (int, float)))})
    table = None

    if role == "retriever":
        facts += [
            {"label": "Returned document", "value": out.get("policy_id")},
            {"label": "Document category", "value": out.get("category")},
            {"label": "Keyword match score", "value": out.get("match_score")},
            {"label": "Matched keywords", "value": out.get("matched_keywords")},
            {"label": "Corpus size", "value": f"{len(POLICY_CORPUS)} policy documents",
             "hint": "The toy corpus has no index or version dates; documents are identified by id."},
        ]
        rows = document_ranking(inp.get("raw_query") or out.get("raw_query") or "")
        for r in rows:
            r["returned"] = r["policy_id"] == out.get("policy_id")
        table = {"title": "How each document scores for this query (the retriever's keyword scoring)",
                 "columns": ["policy_id", "category", "score", "matched_keywords", "returned"],
                 "rows": rows}
    elif role == "tool_caller":
        facts += [
            {"label": "Tool", "value": out.get("tool_name")},
            {"label": "Arguments", "value": out.get("args")},
            {"label": "Tool error", "value": out.get("error")},
            {"label": "Tool calls recorded", "value": len(node.get("tool_calls") or []),
             "hint": "Replays never repeat real side effects: tool calls are sandboxed."},
        ]
        rows = []
        for arg, value in (out.get("args") or {}).items():
            found = _find_value(clean_input(inp), value)
            rows.append({"argument": arg, "value": value, "type": json_type(value),
                         "found_in_input": ", ".join(found) if found else "nowhere"})
        table = {"title": "Where each tool argument comes from",
                 "columns": ["argument", "value", "type", "found_in_input"], "rows": rows}
    elif role == "critic":
        received = sorted((inp.get("tool_result") or {}).keys())
        missing = _missing_context(node, upstream)
        facts += [
            {"label": "Decision", "value": out.get("decision")},
            {"label": "Used fallback", "value": out.get("used_fallback")},
            {"label": "Days since order", "value": out.get("days_since_order")},
            {"label": "Return window (days)", "value": out.get("return_window_days")},
            {"label": "Order fields received", "value": received},
            {"label": "Order fields missing", "value": [m["field"] for m in missing] or "none"},
        ]
    elif role == "planner":
        facts += [
            {"label": "Query type", "value": out.get("query_type")},
            {"label": "Needs order lookup", "value": out.get("needs_order_lookup")},
            {"label": "Needs policy lookup", "value": out.get("needs_policy_lookup")},
            {"label": "Order id", "value": out.get("order_id")},
        ]
    elif role == "executor":
        facts += [
            {"label": "Decision rendered", "value": out.get("decision")},
            {"label": "Decision received", "value": inp.get("decision")},
            {"label": "Confirmation", "value": out.get("confirmation")},
        ]
    hooks = harness_fields(inp)
    if hooks:
        facts.append({"label": "Test-harness settings", "value": {h["field"]: h["value"] for h in hooks},
                      "hint": "Set by the test harness to inject this run's fault, not by the agent."})
    return {"facts": facts, "table": table}


_REPORTED_MISSING = re.compile(r"\b([a-z][a-z_]*) (?:is |was )?missing\b")


def _missing_context(node: Mapping[str, Any], upstream: Mapping[str, Mapping]) -> list[dict]:
    """Order fields that existed upstream but did not reach this node's logic:

      not_passed  the tool caller returned the field, the node's input lacks it
      dropped     the node's own output reports the field as missing although
                  its recorded input contains it (cut from its context)
    """
    inp, out = node.get("input") or {}, node.get("output") or {}
    tool = (upstream.get("tool_caller") or {}).get("output") or {}
    produced = tool.get("result") if isinstance(tool.get("result"), Mapping) else {}
    received = inp.get("tool_result") if isinstance(inp.get("tool_result"), Mapping) else {}
    found: list[dict] = []
    if produced and "tool_result" in inp:
        found += [{"field": k, "value": v, "how": "not_passed"} for k, v in produced.items()
                  if v is not None and received.get(k) is None]
    reported = set(_REPORTED_MISSING.findall(str(out.get("reasoning") or "")))
    found += [{"field": k, "value": received[k], "how": "dropped"} for k in sorted(reported)
              if received.get(k) is not None and not any(f["field"] == k for f in found)]
    return found


# ---------------------------------------------------------------------
# CT-4.1.4 mechanism
# ---------------------------------------------------------------------
def mechanism(node: Mapping[str, Any], corrected: Optional[Mapping], diff: list[dict],
              upstream: Mapping[str, Mapping], failure_type: Optional[str]) -> Optional[dict]:
    """Why this agent's output was the wrong one, from recorded values.

    -> {kind, title, summary, points: [{text, evidence: [...]}], harness?: {...}}
    or None if there is no corrected output to compare with."""
    if corrected is None:
        return None
    role, out, inp = node["agent_role"], node.get("output") or {}, node.get("input") or {}
    found = None
    if role == "retriever":
        found = _retriever(out, corrected, inp)
    elif role == "tool_caller":
        found = _tool_caller(out, corrected, inp, diff)
    elif role == "critic":
        found = _critic(node, out, corrected, upstream)
    elif role == "planner":
        found = _planner(out, corrected)
    elif role == "executor":
        found = _executor(out, corrected, inp)
    if found is None:
        found = _generic(diff)
    if found is None:
        return None
    hooks = harness_fields(inp)
    if hooks:
        found["harness"] = {
            "fields": hooks,
            "text": "In this test run the fault was injected on purpose by the test harness ("
                    + ", ".join(f"input.{h['field']} = {fmt(h['value'])}" for h in hooks)
                    + "). The evidence above is what such a fault looks like from the outside.",
        }
    if failure_type in TAXONOMY:
        found["failure_type"] = {"name": failure_type, "title": TAXONOMY[failure_type].title,
                                 "definition": TAXONOMY[failure_type].definition}
    return found


def _retriever(out, corrected, inp) -> Optional[dict]:
    actual_id, fixed_id = out.get("policy_id"), corrected.get("policy_id")
    if not actual_id or not fixed_id or actual_id == fixed_id:
        return None
    ranking = {r["policy_id"]: r for r in document_ranking(inp.get("raw_query") or out.get("raw_query") or "")}
    a, c = ranking.get(actual_id), ranking.get(fixed_id)
    points = [{
        "text": f"The retriever returned {fmt(actual_id)}; the corrected output uses {fmt(fixed_id)}.",
        "evidence": [ev("returned document", actual_id, "output.policy_id"),
                     ev("corrected document", fixed_id, "corrected_output.policy_id")],
    }]
    if a and c:
        if c["score"] > a["score"]:
            summary = (f"The retriever returned {fmt(actual_id)} although {fmt(fixed_id)} matches this "
                       f"query better ({c['score']:g} keywords vs {a['score']:g}).")
            text = (f"By the retriever's own keyword scoring, {fmt(fixed_id)} scores {c['score']:g} "
                    f"(matching {fmt(c['matched_keywords'])}) and {fmt(actual_id)} scores {a['score']:g} "
                    f"(matching {fmt(a['matched_keywords'])}): the better-matching document was not the one returned.")
        else:
            summary = (f"The retriever returned {fmt(actual_id)}; the answer needed {fmt(fixed_id)}, which "
                       f"keyword matching alone does not rank higher ({c['score']:g} vs {a['score']:g}).")
            text = (f"Keyword scores: {fmt(fixed_id)} {c['score']:g}, {fmt(actual_id)} {a['score']:g}. "
                    "Ranking by keywords would not have found the right document; the retrieval logic itself needs a better signal.")
        points.append({"text": text, "evidence": [
            ev(f"score of {actual_id}", a["score"], "retriever keyword scoring"),
            ev(f"score of {fixed_id}", c["score"], "retriever keyword scoring"),
            ev(f"keywords matched by {fixed_id}", c["matched_keywords"], "retriever keyword scoring"),
        ]})
    if out.get("category") != corrected.get("category"):
        points.append({
            "text": f"The document's category is {fmt(out.get('category'))} where the query needed "
                    f"{fmt(corrected.get('category'))}, so every rule downstream used the wrong policy.",
            "evidence": [ev("category", out.get("category"), "output.category"),
                         ev("corrected category", corrected.get("category"), "corrected_output.category")],
        })
    return {"kind": "wrong_document", "title": "Wrong document retrieved", "summary": summary, "points": points}


def _tool_caller(out, corrected, inp, diff) -> Optional[dict]:
    args = _changes_at(diff, "args")
    if not args:
        return None
    tool = out.get("tool_name")
    clean = clean_input(inp)
    typed = [d for d in args if d["kind"] == "type"]
    if typed:
        d = typed[0]
        name = d["path"].split(".", 1)[1]
        summary = (f"The tool caller passed {name} = {fmt(d['actual'])} (a {json_type(d['actual'])}) to "
                   f"{tool}; the call needs a {json_type(d['corrected'])} ({fmt(d['corrected'])}).")
        points = [{"text": summary, "evidence": [
            ev(f"argument {name}", d["actual"], f"output.{d['path']}"),
            ev(f"corrected {name}", d["corrected"], f"corrected_output.{d['path']}"),
        ]}]
        if out.get("error"):
            points.append({"text": f"The tool rejected the call: {out['error']}",
                           "evidence": [ev("tool error", out["error"], "output.error")]})
        return {"kind": "arg_type", "title": "Tool argument has the wrong type", "summary": summary, "points": points}

    d = args[0]
    name = d["path"].split(".", 1)[1]
    actual_src, fixed_src = _find_value(clean, d["actual"]), _find_value(clean, d["corrected"])
    in_query = _mentions(clean.get("raw_query"), d["corrected"])
    if not actual_src and (fixed_src or in_query):
        where = fixed_src[0] if fixed_src else "input.raw_query"
        summary = (f"The tool caller called {tool} with {name} = {fmt(d['actual'])}, a value that appears "
                   f"nowhere in its input; the input has {fmt(d['corrected'])} ({where}).")
        points = [{"text": summary, "evidence": [
            ev(f"argument {name}", d["actual"], f"output.{d['path']}"),
            ev(f"{name} in the input", d["corrected"], where),
        ]}]
        result_changes = [c for c in _changes_at(diff, "result") if c["kind"] in ("changed", "type")]
        if result_changes:
            shown = ", ".join(f"{c['path'].split('.', 1)[1]} {fmt(c['actual'])} instead of {fmt(c['corrected'])}"
                              for c in result_changes[:3])
            points.append({"text": f"So the tool returned a different record: {shown}.",
                           "evidence": [ev(f"result.{c['path'].split('.', 1)[1]}", c["actual"], f"output.{c['path']}")
                                        for c in result_changes[:3]]})
        return {"kind": "ungrounded_arg", "title": "Tool argument not grounded in the input",
                "summary": summary, "points": points}

    summary = f"The tool caller called {tool} with {name} = {fmt(d['actual'])}; the corrected call uses {fmt(d['corrected'])}."
    return {"kind": "wrong_arg", "title": "Wrong tool argument", "summary": summary, "points": [{
        "text": summary, "evidence": [ev(f"argument {name}", d["actual"], f"output.{d['path']}"),
                                      ev(f"corrected {name}", d["corrected"], f"corrected_output.{d['path']}")]}]}


def _critic(node, out, corrected, upstream) -> Optional[dict]:
    missing = _missing_context(node, upstream)
    if not missing:
        return None
    points = []
    not_passed = [m for m in missing if m["how"] == "not_passed"]
    dropped = [m for m in missing if m["how"] == "dropped"]
    if not_passed:
        points.append({
            "text": "The critic never received " + ", ".join(m["field"] for m in not_passed)
                    + ", although the tool caller returned "
                    + ", ".join(f"{m['field']} = {fmt(m['value'])}" for m in not_passed) + ".",
            "evidence": [ev(f"tool caller result.{m['field']}", m["value"], f"tool_caller.output.result.{m['field']}")
                         for m in not_passed]
                        + [ev("fields the critic received", sorted((node.get('input') or {}).get('tool_result') or {}),
                              "input.tool_result")]})
    if dropped:
        points.append({
            "text": "The critic reported " + ", ".join(m["field"] for m in dropped)
                    + " as missing, although its recorded input contains "
                    + ", ".join(f"{m['field']} = {fmt(m['value'])}" for m in dropped)
                    + ": the field was cut from its context before its logic used it.",
            "evidence": [ev("critic's reasoning", out.get("reasoning"), "output.reasoning")]
                        + [ev(f"tool caller result.{m['field']}", m["value"], f"input.tool_result.{m['field']}")
                           for m in dropped]})
    summary = points[0]["text"]
    if out.get("used_fallback"):
        points.append({
            "text": f"Lacking {'it' if len(missing) == 1 else 'them'}, the critic fell back to {fmt(out.get('decision'))} "
                    f"(used_fallback = true); with the {'field' if len(missing) == 1 else 'fields'} restored it "
                    f"decides {fmt(corrected.get('decision'))}.",
            "evidence": [ev("decision", out.get("decision"), "output.decision"),
                         ev("used_fallback", True, "output.used_fallback"),
                         ev("corrected decision", corrected.get("decision"), "corrected_output.decision")],
        })
    return {"kind": "missing_context", "title": "Needed information did not reach the agent",
            "summary": summary, "points": points}


def _planner(out, corrected) -> Optional[dict]:
    if out.get("query_type") == corrected.get("query_type"):
        return None
    summary = (f"The planner classified the query as {fmt(out.get('query_type'))}; the run needed "
               f"{fmt(corrected.get('query_type'))}, which changes which agents run.")
    flags = [k for k in ("needs_order_lookup", "needs_policy_lookup") if out.get(k) != corrected.get(k)]
    evidence = [ev("query_type", out.get("query_type"), "output.query_type"),
                ev("corrected query_type", corrected.get("query_type"), "corrected_output.query_type")]
    evidence += [ev(k, out.get(k), f"output.{k}") for k in flags]
    return {"kind": "misrouted", "title": "Query routed to the wrong path", "summary": summary,
            "points": [{"text": summary, "evidence": evidence}]}


def _executor(out, corrected, inp) -> Optional[dict]:
    given, rendered = inp.get("decision"), out.get("decision")
    if given is not None and rendered is not None and given != rendered:
        summary = (f"The executor rendered the decision {fmt(rendered)} although the critic decided "
                   f"{fmt(given)}.")
        return {"kind": "decision_mismatch", "title": "Rendered a different decision than it was given",
                "summary": summary, "points": [{"text": summary, "evidence": [
                    ev("decision received", given, "input.decision"),
                    ev("decision rendered", rendered, "output.decision")]}]}
    return None


def _generic(diff) -> Optional[dict]:
    if not diff:
        return None
    fields = sorted({d["path"].split(".")[0] for d in diff})
    summary = ("No specific pattern was recognised; the correction changes " + ", ".join(fields) + ".")
    return {"kind": "changed_fields", "title": "Output differs from the corrected output", "summary": summary,
            "points": [{"text": f"{d['path']}: {fmt(d['actual'])} -> {fmt(d['corrected'])}",
                        "evidence": [ev(d["path"], d["actual"], f"output.{d['path']}"),
                                     ev(f"corrected {d['path']}", d["corrected"], f"corrected_output.{d['path']}")]}
                       for d in diff[:6]]}


# ---------------------------------------------------------------------
# CT-4.1.6 suggested fix
# ---------------------------------------------------------------------
def suggest_fix(mech: Optional[dict], diff: list[dict], blame: Optional[Mapping], verdict: Optional[str],
                batch_joint: Optional[Mapping], role: str) -> Optional[dict]:
    """-> {patch, verified, steps: [{text}], note?} or None without a correction."""
    if not diff or blame is None:
        return None
    fixes, valid = blame.get("fixes", 0), blame.get("valid_trials", 0)
    if blame.get("outcome_after_intervention") and fixes:
        verified = {"status": "fixes", "text": f"Replay evidence: with only this change, the final answer becomes "
                                              f"correct in {fixes} of {valid} trial(s)."}
    elif verdict == "joint_cause" and batch_joint and role in (batch_joint.get("blamed") or []):
        others = [r for r in batch_joint.get("blamed") or [] if r != role]
        verified = {"status": "joint", "text": "Replay evidence: this change alone does not fix the answer; "
                                              f"together with correcting {', '.join(others)} it does (joint repair)."}
    else:
        verified = {"status": "not_enough", "text": "Replay evidence: this change alone does not fix the final answer."}

    kind = (mech or {}).get("kind")
    ev_of = {e["label"]: e["value"] for p in (mech or {}).get("points", []) for e in p["evidence"]}
    steps: list[str] = []
    if kind == "wrong_document":
        fixed = next((d["corrected"] for d in diff if d["path"] == "policy_id"), None)
        steps = [
            "Rank all candidate documents and return the best match instead of a fixed or default one"
            + (f"; for this query that is {fmt(fixed)}." if fixed else "."),
            "Route by item category before policy lookup, so category-specific policies win over the general one.",
            "Add this query as a regression test that must retrieve " + (fmt(fixed) if fixed else "the corrected document") + ".",
        ]
    elif kind == "ungrounded_arg":
        steps = [
            "Take tool arguments only from fields the planner extracted, never generate them.",
            "Before calling the tool, reject any id that does not appear in the agent's input.",
        ]
    elif kind == "arg_type":
        steps = [
            "Validate arguments against the tool's schema before the call.",
            "Parse numeric strings into numbers (e.g. '49.99 dollars' -> 49.99), or fail with a clear error.",
        ]
    elif kind == "missing_context":
        fields = sorted({k.replace("tool caller result.", "") for k in ev_of if k.startswith("tool caller result.")})
        steps = [
            f"Pass the full tool result to this agent; {', '.join(fields) or 'required fields'} "
            f"{'was' if len(fields) == 1 else 'were'} cut from its context.",
            "Fail loudly when a required field is missing instead of falling back to a default decision.",
        ]
    elif kind == "misrouted":
        steps = ["Check the planner's routing rules for this kind of query, and add the query as a routing test."]
    elif kind == "decision_mismatch":
        steps = ["Render exactly the decision the critic made; do not re-decide in the executor."]
    else:
        steps = ["Make the agent produce the corrected values for: "
                 + ", ".join(sorted({d['path'] for d in diff})[:6]) + "."]
    out = {"patch": diff, "verified": verified, "steps": [{"text": s} for s in steps],
           "basis": f"rule for '{kind}'" if kind else "changed fields"}
    if (mech or {}).get("harness"):
        out["note"] = ("This fault was injected by the test harness, so removing the harness setting also 'fixes' "
                       "this run. The steps above are what would prevent the same failure in a real pipeline.")
    return out
