"""
Stage-input builders — CausalTrace (CT-1.7.1, review finding F8)

Pure functions that build the recorded `input` of the critic and executor
nodes from upstream outputs. `run_pipeline` calls them for the original run
and the Phase 2 replay engine calls the SAME functions after substituting
one node's output, so the two can never drift apart.

Rules: no I/O, no mutation of arguments. Any upstream stage may be None
(skipped stages: retriever on order-status/refund, tool_caller on policy
questions).

CT-2.1.3 adds the retriever/tool_caller builders and the stage-gating
helpers, so the replay engine re-derives *every* downstream stage's input —
and whether that stage runs at all — exactly as `run_pipeline` does.
"""
from __future__ import annotations

from typing import Any, Optional

# Fault-injection hooks (CT-1.1.8–1.1.11). They live in a node's recorded
# input; the causal engine needs to know which keys they are (to keep them on
# downstream nodes during replay, and to strip them when "correcting" a node).
#
# CT-3.1.2 adds planner and executor hooks so the failure classifier's
# training data covers every role and the `other` / executor-side
# `context_truncation` classes (classifier/scenarios.py):
#   planner.force_query_type        misroute the query (wrong query_type)
#   executor.force_decision         render a decision other than the critic's
#   executor.drop_context_fields    executor input keys it never sees
INJECTION_HOOKS = {
    "planner": ("force_query_type",),
    "retriever": ("force_policy_id",),
    "tool_caller": ("force_order_id", "force_amount"),
    "critic": ("truncate_fields",),
    "executor": ("force_decision", "drop_context_fields"),
}
ALL_INJECTION_KEYS = frozenset(k for keys in INJECTION_HOOKS.values() for k in keys)


def retriever_runs(planner_out: dict) -> bool:
    return bool(planner_out.get("needs_policy_lookup"))


def tool_caller_runs(planner_out: dict) -> bool:
    return bool(planner_out.get("needs_order_lookup"))


def build_planner_input(query: str, force_query_type: Optional[str] = None) -> dict:
    planner_input = {"query": query}
    if force_query_type is not None:
        planner_input["force_query_type"] = force_query_type
    return planner_input


def build_retriever_input(planner_out: dict, force_policy_id: Optional[str] = None) -> dict:
    retriever_input = {"raw_query": planner_out["raw_query"]}
    if force_policy_id is not None:
        retriever_input["force_policy_id"] = force_policy_id
    return retriever_input


def build_tool_caller_input(
    planner_out: dict,
    order_amounts: Optional[dict] = None,
    force_order_id: Optional[str] = None,
    force_amount: Optional[Any] = None,
) -> dict:
    tool_input = dict(planner_out)
    if order_amounts is not None:
        tool_input["order_amounts"] = order_amounts
    if force_order_id is not None:
        tool_input["force_order_id"] = force_order_id
    if force_amount is not None:
        tool_input["force_amount"] = force_amount
    return tool_input


def build_critic_input(
    planner_out: dict,
    retriever_out: Optional[dict],
    tool_out: Optional[dict],
    truncate_fields: Optional[list] = None,
) -> dict:
    critic_input = {
        **planner_out,
        "policy_id": retriever_out["policy_id"] if retriever_out else None,
        "category": retriever_out["category"] if retriever_out else None,
        "tool_result": tool_out["result"] if tool_out else None,
        "tool_error": tool_out["error"] if tool_out else None,
    }
    # CT-1.5.2 F1: the truncation hook is part of the recorded input so a
    # replay reproduces it. Added only when set, so clean runs are unchanged.
    if truncate_fields:
        critic_input["truncate_fields"] = list(truncate_fields)
    return critic_input


def build_executor_input(
    planner_out: dict,
    retriever_out: Optional[dict],
    tool_out: Optional[dict],
    critic_out: dict,
    force_decision: Optional[str] = None,
    drop_context_fields: Optional[list] = None,
) -> dict:
    executor_input = {
        **planner_out,
        "decision": critic_out["decision"],
        "reasoning": critic_out["reasoning"],
        "tool_result": tool_out["result"] if tool_out else None,
        "tool_error": tool_out["error"] if tool_out else None,
        "policy_text": retriever_out["policy_text"] if retriever_out else None,
        "category": retriever_out["category"] if retriever_out else None,
    }
    # CT-3.1.2 hooks: recorded in the input (like truncate_fields) so a
    # replay reproduces them; added only when set, so clean runs are unchanged.
    if force_decision is not None:
        executor_input["force_decision"] = force_decision
    if drop_context_fields:
        executor_input["drop_context_fields"] = list(drop_context_fields)
    return executor_input
