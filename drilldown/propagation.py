"""How a corrected output travels downstream in the counterfactual run (CT-4.1.5).

Compares, agent by agent after the corrected one, the original run's output
with the counterfactual run's output (`replayed_downstream`, stored by the
blame report since CT-4.1), then the final answer before and after.
"""
from __future__ import annotations

from typing import Any, Mapping, Optional

from drilldown.diff import diff_outputs, summarize

ROLE_ORDER = ("planner", "retriever", "tool_caller", "critic", "executor")


def answer_text(final_output: Optional[Mapping]) -> Optional[str]:
    if not final_output:
        return None
    if final_output.get("response_text"):
        return final_output["response_text"]
    return None


def _order(role: str) -> int:
    return ROLE_ORDER.index(role) if role in ROLE_ORDER else len(ROLE_ORDER)


def propagation(trace: Mapping[str, Any], role: str, blame: Optional[Mapping],
                original_final: Optional[Mapping], original_correct: Optional[bool]) -> Optional[dict]:
    """-> {available, reason?, steps: [...], final: {...}} or None if never replayed.

    step: {role, status, changes, n_changes, summary}
      changed    re-run in the counterfactual run, output differs
      unchanged  re-run, same output
      skipped    ran originally, did not run in the counterfactual run
      added      did not run originally, ran in the counterfactual run
    """
    if blame is None:
        return None
    downstream = blame.get("replayed_downstream")
    final = {
        "before": answer_text(original_final),
        "after": answer_text(blame.get("replayed_final_output")),
        "correct_before": original_correct,
        "correct_after": blame.get("outcome_after_intervention"),
    }
    if downstream is None:
        reason = ("This replay batch predates downstream tracking, so only the final answer is known. "
                  "Replay the run again to see the agent-by-agent path.")
        if blame.get("correction_failed"):
            reason = "The corrector failed on this agent, so nothing was replayed."
        return {"available": False, "reason": reason, "steps": [], "final": final}

    nodes = {n["agent_role"]: n for n in trace.get("nodes", [])}
    me = _order(role)
    outputs = downstream.get("outputs") or {}
    rerun, skipped = set(downstream.get("reexecuted") or []), set(downstream.get("skipped") or [])
    roles = sorted({r for r in set(nodes) | rerun | skipped if _order(r) > me}, key=_order)

    steps = []
    for r in roles:
        if not downstream:  # identity correction: nothing replayed, nothing changed
            steps.append({"role": r, "status": "unchanged", "changes": [], "n_changes": 0,
                          "summary": "same output (the correction changed nothing)"})
            continue
        if r in rerun and r in nodes:
            changes = diff_outputs(nodes[r].get("output") or {}, outputs.get(r) or {})
            steps.append({"role": r, "status": "changed" if changes else "unchanged",
                          "changes": changes[:8], "n_changes": len(changes),
                          "summary": summarize(changes) if changes else "same output",
                          "original_output": nodes[r].get("output"), "replayed_output": outputs.get(r)})
        elif r in rerun:
            steps.append({"role": r, "status": "added", "changes": [], "n_changes": 0,
                          "summary": "ran only in the counterfactual run", "replayed_output": outputs.get(r)})
        elif r in skipped and r in nodes:
            steps.append({"role": r, "status": "skipped", "changes": [], "n_changes": 0,
                          "summary": "did not run in the counterfactual run"})
    return {"available": True, "steps": steps, "final": final}
