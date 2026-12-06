"""
The explanation generator's input: a fact sheet — CausalTrace (CT-3.2.1)

    facts = build_facts(report_dict)     # BlameReport.to_dict() / a stored replay batch
    facts["nodes.retriever.blame"]       # -> 1.0

Architecture §6 / scope principle 4: the generator sees ONLY causal-test
outputs (blame scores, before/after outcome, failure type), never raw logs.
That is enforced here by a whitelist, not by prompt wording:

  * Only the fields named in RUN_FIELDS / NODE_FIELDS / the joint block
    are copied, each under a stable dotted id. Everything else in the
    report is dropped, in particular every field that can carry trace
    content: node inputs/outputs, `corrected_output`,
    `replayed_final_output`, `errors`, `node_id`s, `run_id`, and
    `test_case_name` (a case name like "injected-stale-retrieval-1" would
    leak the label to the model).
  * Values are scalars or short lists of agent roles / field names, all
    produced by the causal engine or the classifier.
  * The only text that is not run data is a one-line meaning of each
    predicted failure type (`taxonomy.<type>`, from TYPE_MEANINGS): the
    system's own vocabulary, so the explanation can say what the type means.
    Written without digits or agent names, so quoting it can never trip
    the guardrails' number / agent checks (classifier/taxonomy.py's longer
    definitions contain examples like "30-day policy").

A fact id is what the explanation cites (`referenced_fields` in the
`explanations` table, Data Model §10), so a reviewer can check every claim
against a field instead of re-reading logs.
"""
from __future__ import annotations

from typing import Any, Mapping

from classifier.taxonomy import FAILURE_TYPES, TAXONOMY

ROLES = ("planner", "retriever", "tool_caller", "critic", "executor")

# run-level report key -> fact id (same name), with what it means
RUN_FIELDS = {
    "original_correct": "was the pipeline's final answer correct before any correction (the 'before' outcome)",
    "verdict": "root_cause | joint_cause | unattributed | inconclusive | not_failed",
    "primary_root_cause": "the agent the causal test blames first (None if no root cause)",
    "root_causes": "every agent established as a root cause",
    "contributors": "agents with non-zero blame",
    "tie": "several agents' single corrections each fixed the answer",
    "tie_break": "how a tie was ordered",
    "corrector": "how corrected outputs were produced: reference (deterministic) or llm",
    "trials_per_node": "replay trials run per corrected agent",
    "failure_type": "the classifier's failure type for the primary root cause",
}

# per-node report key -> fact id suffix, with what it means
NODE_FIELDS = {
    "blame": "share of the failure attributed to this agent (0-1; shown as a percentage)",
    "rank": "blame rank (1 = most blamed; None if zero blame)",
    "fixes": "replay trials in which correcting ONLY this agent made the final answer correct",
    "valid_trials": "replay trials that completed for this agent",
    "sufficiency": "fixes / valid_trials",
    "breaks": "trials in which correcting this agent made things worse",
    "changed": "did the correction actually change this agent's output",
    "outcome_after_intervention": "was the final answer correct after correcting only this agent (the 'after' outcome)",
    "correction_failed": "the corrector could not produce a corrected output for this agent",
    "predicted_failure_type": "the classifier's failure type for this agent (blamed agents only)",
    "failure_type_confidence": "the classifier's probability for that type (0-1)",
}

# What each failure type means, in one line (see the module docstring).
TYPE_MEANINGS = {
    "hallucinated_tool_arg": "a tool was called with a well-typed argument that is not grounded in the agent's input",
    "schema_mismatch": "a value did not match the type or format its consumer expects",
    "stale_retrieval": "a valid but wrong or outdated document was retrieved for the query",
    "context_truncation": "information the agent needed existed upstream but did not reach it",
    "other": "a failure outside the four named types, such as misrouting a request or mishandling a decision",
}
assert set(TYPE_MEANINGS) == set(FAILURE_TYPES)

JOINT_DESCRIPTIONS = {
    "joint.fixed": "correcting the joint set of agents together made the final answer correct",
    "joint.repaired": "the agents corrected together in the joint test",
    "joint.necessary": "agents without whose correction the joint fix fails",
    "joint.leave_one_out": "final answer correct when this one agent is left uncorrected",
    "joint.changed_fields": "names of the output fields the joint correction changed for this agent",
}


def _as_list(v) -> list:
    return list(v) if isinstance(v, (list, tuple)) else []


def build_facts(report: Mapping[str, Any]) -> dict:
    """Ordered {fact id: value} from a blame report dict. Pure and deterministic."""
    facts: dict[str, Any] = {}
    for key in RUN_FIELDS:
        if key in report:
            value = report[key]
            facts[key] = _as_list(value) if key in ("root_causes", "contributors") else value

    nodes = [n for n in report.get("nodes") or [] if n.get("agent_role") in ROLES]
    facts["agents_tested"] = [n["agent_role"] for n in nodes]
    facts["n_agents_tested"] = len(nodes)
    for n in nodes:
        role = n["agent_role"]
        for key in NODE_FIELDS:
            if key in n:
                facts[f"nodes.{role}.{key}"] = n[key]

    joint = report.get("joint")
    if isinstance(joint, Mapping):
        facts["joint.fixed"] = joint.get("fixed")
        facts["joint.repaired"] = _as_list(joint.get("repaired"))
        facts["joint.necessary"] = _as_list(joint.get("necessary"))
        for role, ok in (joint.get("leave_one_out") or {}).items():
            if role in ROLES:
                facts[f"joint.leave_one_out.{role}"] = ok
        for step in joint.get("steps") or []:
            if step.get("role") in ROLES and step.get("action") == "corrected":
                facts[f"joint.changed_fields.{step['role']}"] = sorted(step.get("changed_fields") or [])

    # A null fact says nothing citable (e.g. rank of an unblamed agent), except
    # that no primary root cause exists, which the explanation must be able to state.
    facts = {k: v for k, v in facts.items() if v is not None or k == "primary_root_cause"}

    types = {v for k, v in facts.items()
             if (k == "failure_type" or k.endswith(".predicted_failure_type")) and v in TAXONOMY}
    for t in sorted(types):
        facts[f"taxonomy.{t}"] = TYPE_MEANINGS[t]
    return facts


def describe(fact_id: str) -> str:
    """What a fact id means (shown next to each fact in the prompt)."""
    if fact_id in RUN_FIELDS:
        return RUN_FIELDS[fact_id]
    if fact_id == "agents_tested":
        return "agents that ran and were tested, in pipeline order"
    if fact_id == "n_agents_tested":
        return "how many agents were tested"
    if fact_id.startswith("nodes."):
        return NODE_FIELDS.get(fact_id.rsplit(".", 1)[1], "")
    if fact_id.startswith("taxonomy."):
        t = fact_id.split(".", 1)[1]
        return f"what the failure type {t} ({TAXONOMY[t].title}) means"
    for prefix, text in JOINT_DESCRIPTIONS.items():
        if fact_id == prefix or fact_id.startswith(prefix + "."):
            return text
    return ""


def roles_in_value(value) -> set:
    """Agent roles named by a fact's value (e.g. root_causes = ["retriever"])."""
    values = value if isinstance(value, list) else [value]
    return {v for v in values if v in ROLES}


def roles_of_fact(fact_id: str, value) -> set:
    """Agent roles a fact is about: the node it belongs to, plus any role in its value."""
    parts = fact_id.split(".")
    own = {p for p in parts if p in ROLES}
    return own | roles_in_value(value)


__all__ = ["NODE_FIELDS", "ROLES", "RUN_FIELDS", "TYPE_MEANINGS", "build_facts", "describe", "roles_in_value", "roles_of_fact"]
