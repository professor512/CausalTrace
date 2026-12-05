"""
Stage-input builders — CausalTrace (CT-1.7.1, review finding F8)

Pure functions that build the recorded `input` of the critic and executor
nodes from upstream outputs. `run_pipeline` calls them for the original run
and the Phase 2 replay engine calls the SAME functions after substituting
one node's output, so the two can never drift apart.

Rules: no I/O, no mutation of arguments. Any upstream stage may be None
(skipped stages: retriever on order-status/refund, tool_caller on policy
questions).
"""
from __future__ import annotations

from typing import Optional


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
) -> dict:
    return {
        **planner_out,
        "decision": critic_out["decision"],
        "reasoning": critic_out["reasoning"],
        "tool_result": tool_out["result"] if tool_out else None,
        "tool_error": tool_out["error"] if tool_out else None,
        "policy_text": retriever_out["policy_text"] if retriever_out else None,
        "category": retriever_out["category"] if retriever_out else None,
    }