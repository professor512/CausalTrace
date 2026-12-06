"""
Plain-text rendering of a blame report — CausalTrace (CT-2.4.1)

`format_blame_report(report)` takes a `BlameReport`, its `to_dict()`, or a
stored batch (`api.db.replay_store.load_replay_batch`) and returns the table
the CLI prints:

    Run 3f2c…  case injected-stale-retrieval-1  corrector=reference  trials/node=1
    Verdict: ROOT CAUSE -> retriever

      agent        blame  bar                    sufficiency  fixes  rank
      planner       0.0%                                 0.00    0/1
      retriever   100.0%  ####################           1.00    1/1     1  <- root cause
      ...

Pure: no database, no I/O.
"""
from __future__ import annotations

from typing import Any, Mapping

BAR_WIDTH = 20

_VERDICT_TEXT = {
    "not_failed": "NOT FAILED (the run was correct; nothing to blame)",
    "root_cause": "ROOT CAUSE",
    "joint_cause": "JOINT CAUSE (no single agent fixes it; these fix it together)",
    "unattributed": "UNATTRIBUTED (no correction fixed the run, alone or jointly)",
    "inconclusive": "INCONCLUSIVE (corrections failed on some agents; see errors)",
}


def _as_dict(report: Any) -> Mapping[str, Any]:
    return report.to_dict() if hasattr(report, "to_dict") else report


def format_blame_report(report: Any) -> str:
    r = _as_dict(report)
    lines = []
    head = f"Run {r.get('run_id')}"
    name = r.get("test_case_name")
    if name:
        head += f"  case {name}"
    head += f"  corrector={r.get('corrector')}  trials/node={r.get('trials_per_node')}"
    if r.get("replay_batch_id"):
        head += f"\nReplay batch {r['replay_batch_id']}"
    lines.append(head)

    verdict = _VERDICT_TEXT.get(r["verdict"], r["verdict"])
    roots = r.get("root_causes") or []
    if roots:
        verdict += " -> " + " + ".join(roots)
        if r.get("tie") and r.get("verdict") == "root_cause":
            verdict += f"  (tie; primary = {r.get('primary_root_cause')}, rule: {r.get('tie_break')})"
    lines.append(f"Verdict: {verdict}")
    lines.append("")
    lines.append(f"  {'agent':12} {'blame':>7}  {'':{BAR_WIDTH}}  {'sufficiency':>11}  {'fixes':>5}  rank")

    for n in r["nodes"]:
        blame = float(n.get("blame") or 0.0)
        bar = "#" * round(blame * BAR_WIDTH)
        fixes = f"{n.get('fixes', 0)}/{n.get('valid_trials', 0)}"
        rank = str(n["rank"]) if n.get("rank") else ""
        mark = "  <- root cause" if n["agent_role"] in roots else ""
        if n.get("correction_failed"):
            mark += "  (correction failed)"
        lines.append(
            f"  {n['agent_role']:12} {100 * blame:6.1f}%  {bar:{BAR_WIDTH}}  "
            f"{float(n.get('sufficiency') or 0):11.2f}  {fixes:>5}  {rank:>4}{mark}"
        )

    errors = [(n["agent_role"], e) for n in r["nodes"] for e in dict.fromkeys(n.get("errors") or [])]
    if errors:
        lines.append("")
        lines.append("Correction errors:")
        for role, err in errors:
            lines.append(f"  {role}: {err[:200]}")

    joint = r.get("joint")
    if joint:
        lines.append("")
        lines.append(f"Joint repair: repaired={joint.get('repaired')} fixed={joint.get('fixed')} "
                     f"necessary={joint.get('necessary')}")

    cost = r.get("cost") or {}
    lines.append("")
    lines.append(
        f"Replays: {cost.get('n_replays', 0)}   corrections: {cost.get('n_corrections', 0)}   "
        f"tokens: {(cost.get('token_usage') or {}).get('total_tokens', 0)}   "
        f"suppressed side effects: {r.get('suppressed_side_effects', 0)}"
    )
    return "\n".join(line.rstrip() for line in lines)
