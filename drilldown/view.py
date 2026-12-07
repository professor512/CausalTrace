"""Assemble the Screen 3 view of one agent (CT-4.1): the response of
GET /runs/{run_id}/agents/{role}."""
from __future__ import annotations

from typing import Any, Mapping, Optional

from drilldown.diff import diff_outputs
from drilldown.evidence import harness_fields, mechanism, metadata, suggest_fix
from drilldown.propagation import ROLE_ORDER, answer_text, propagation


class AgentNotInRunError(LookupError):
    """The run has no node with this agent role."""


def _joint_correction(batch: Optional[Mapping], role: str) -> Optional[dict]:
    """`role`'s step in the joint repair, if it was part of one:
    {output_before (its output once upstream was repaired), corrected_output}."""
    joint = (batch or {}).get("joint") or {}
    if role not in (joint.get("blamed") or []):
        return None
    for step in joint.get("steps") or []:
        if step.get("role") == role and step.get("action") == "corrected" and step.get("corrected_output"):
            return step
    return None


def _status(blame: Optional[Mapping], batch: Optional[Mapping], joint_fix: Optional[dict] = None,
            role: str = "") -> tuple[str, str]:
    if batch is None:
        return "not_replayed", "This run has not been replayed yet: there is no corrected output to compare with."
    if blame is None:
        return "not_tested", "This agent was not part of the replay batch."
    if blame.get("correction_failed"):
        errors = "; ".join(blame.get("errors") or []) or "unknown error"
        return "correction_failed", f"The corrector could not produce a corrected output for this agent ({errors})."
    if (blame.get("blame") or 0) > 0 and batch.get("verdict") == "joint_cause":
        others = [r for r in (batch.get("joint") or {}).get("blamed") or [] if r != role]
        return "blamed", (f"Joint cause: correcting this agent alone does not fix the answer, but together with "
                          f"{', '.join(others)} it does, and the fix needs both.")
    if not blame.get("changed"):
        return "unchanged", "The corrector found nothing to change in this agent's output."
    if (blame.get("blame") or 0) > 0:
        return "blamed", "Correcting this agent changes the outcome: it carries blame for the failure."
    return "changed_not_blamed", ("The corrector changed this agent's output, but that change alone does not "
                                  "fix the final answer, so the agent carries no blame.")


def _propagation(trace, role, blame, run, source, batch) -> Optional[dict]:
    if source == "single":
        return propagation(trace, role, blame, run.get("final_output"), run.get("is_correct"))
    if source == "joint":
        blamed = ((batch or {}).get("joint") or {}).get("blamed") or []
        return {"available": False, "steps": [],
                "reason": ("Corrected alone, this agent changes nothing downstream: the other fault still decides "
                           f"the answer. Only correcting {' + '.join(blamed)} together fixes it (joint repair)."),
                "final": {"before": answer_text(run.get("final_output")), "after": None,
                          "correct_before": run.get("is_correct"),
                          "correct_after": ((batch or {}).get("joint") or {}).get("fixed")}}
    return None


def build_drilldown(trace: Mapping[str, Any], run: Mapping[str, Any], batch: Optional[Mapping[str, Any]],
                    role: str) -> dict:
    """`trace`: Trace.to_dict() / load_trace_dict(); `run`: run fields (run_id, is_correct,
    final_output, test_case_name, injected_failure_type); `batch`: load_replay_batch() or None."""
    nodes = sorted(trace.get("nodes", []), key=lambda n: n["sequence_index"])
    node = next((n for n in nodes if n["agent_role"] == role), None)
    if node is None:
        raise AgentNotInRunError(f"run {run.get('run_id')} has no {role!r} agent "
                                 f"(it has: {', '.join(n['agent_role'] for n in nodes)})")
    upstream = {n["agent_role"]: n for n in nodes if n["sequence_index"] < node["sequence_index"]}
    by_node = {b["node_id"]: b for b in (batch or {}).get("nodes", [])}
    blame = by_node.get(node["node_id"])
    roots = set((batch or {}).get("root_causes") or [])
    joint_fix = _joint_correction(batch, role) if (blame or {}).get("blame") else None
    status, status_text = _status(blame, batch, joint_fix, role)

    compared = node.get("output") or {}
    if blame and blame.get("changed"):
        corrected, source = blame.get("corrected_output"), "single"
    elif joint_fix is not None:
        # A joint-cause agent: corrected alone it changes nothing, because the
        # other fault still decides. Its own fault shows once upstream is
        # repaired, so compare its output in that repaired world (the joint
        # repair records it) with its correction there.
        corrected, source = joint_fix.get("corrected_output"), "joint"
        compared = joint_fix.get("output_before") or compared
    else:
        corrected, source = None, None
    diff = diff_outputs(compared, corrected) if corrected is not None else []
    failure_type = (blame or {}).get("predicted_failure_type")
    mech = mechanism({**node, "output": compared}, corrected, diff, upstream, failure_type) \
        if status == "blamed" else None
    fix = suggest_fix(mech, diff, blame, (batch or {}).get("verdict"), (batch or {}).get("joint"), role) \
        if status == "blamed" else None

    agents = []
    for n in nodes:
        b = by_node.get(n["node_id"])
        agents.append({"role": n["agent_role"], "node_id": n["node_id"], "sequence_index": n["sequence_index"],
                       "blame": b.get("blame") if b else None, "is_root": n["agent_role"] in roots})

    return {
        "run": {
            "run_id": run.get("run_id"),
            "test_case_name": run.get("test_case_name"),
            "is_correct": run.get("is_correct"),
            "injected_failure_type": run.get("injected_failure_type"),
            "final_answer": answer_text(run.get("final_output")),
        },
        "replay": None if batch is None else {
            "replay_batch_id": batch.get("replay_batch_id"),
            "corrector": batch.get("corrector"),
            "verdict": batch.get("verdict"),
            "root_causes": batch.get("root_causes") or [],
            "started_at": batch.get("started_at"),
        },
        "agents": agents,
        "role_order": [r for r in ROLE_ORDER if any(a["role"] == r for a in agents)],
        "agent": {
            "role": role,
            "node_id": node["node_id"],
            "sequence_index": node["sequence_index"],
            "input": node.get("input"),
            "harness_fields": harness_fields(node.get("input") or {}),
            "output": node.get("output"),
            "tool_calls": node.get("tool_calls") or [],
            "metadata": metadata(node, upstream),
        },
        "status": status,
        "status_text": status_text,
        "blame": None if blame is None else {
            k: blame.get(k) for k in ("blame", "rank", "fixes", "breaks", "trials", "valid_trials", "changed",
                                      "correction_failed", "outcome_after_intervention", "model_used", "errors",
                                      "predicted_failure_type", "failure_type_confidence")
        } | {"is_root": role in roots},
        # what the corrected output is compared with: the recorded output, or for a
        # joint cause its output once the upstream fault was repaired
        "compared_output": compared if corrected is not None else None,
        "comparison": None if corrected is None else ("recorded" if source == "single" else "upstream_repaired"),
        "corrected_output": corrected,
        # single: corrected alone (single-node replay); joint: corrected inside the
        # joint repair, after upstream agents were corrected, so part of the
        # difference can come from them
        "correction_source": source,
        "diff": diff,
        "mechanism": mech,
        "propagation": _propagation(trace, role, blame, run, source, batch),
        "fix": fix,
    }
