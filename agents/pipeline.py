"""
Pipeline orchestrator — CausalTrace toy pipeline (CT-1.1.6)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional

from critic import critic_agent
from executor import executor_agent
from planner import llm_based_plan_with_usage, planner_agent
from retriever import retriever_agent
from tool_caller import tool_caller_agent


AGENT_SEQUENCE = ("planner", "retriever", "tool_caller", "critic", "executor")


@dataclass
class Step:
    agent_role: str
    sequence_index: int
    input: dict
    output: dict
    token_usage: Optional[dict] = None
    model_used: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "agent_role": self.agent_role,
            "sequence_index": self.sequence_index,
            "input": self.input,
            "output": self.output,
            "token_usage": self.token_usage,
            "model_used": self.model_used,
        }


@dataclass
class PipelineRun:
    raw_query: str
    steps: list[Step] = field(default_factory=list)
    final_output: dict = field(default_factory=dict)

    def step(self, agent_role: str) -> Optional[Step]:
        for s in self.steps:
            if s.agent_role == agent_role:
                return s
        return None

    def to_dict(self) -> dict:
        return {
            "raw_query": self.raw_query,
            "steps": [s.to_dict() for s in self.steps],
            "final_output": self.final_output,
        }


def run_pipeline(
    query: str,
    *,
    order_amounts: Optional[dict] = None,
    llm_client: Any = None,
    force_order_id: Optional[str] = None,
    force_amount: Optional[Any] = None,
    force_policy_id: Optional[str] = None,
    truncate_fields: Optional[list[str]] = None,
) -> PipelineRun:
    run = PipelineRun(raw_query=query)
    idx = 0

    # 1. planner — always runs.
    #
    # CT-1.6.1: when an llm_client is supplied, route through
    # llm_based_plan_with_usage so this Step actually captures real
    # token_usage/model_used (the plain planner_agent() call below has no
    # way to surface that — it only returns the plain output dict, per
    # every agent's dict-in/dict-out contract). With llm_client=None,
    # behavior is byte-for-byte identical to before this change:
    # planner_agent() routes straight to rule_based_plan with no LLM
    # involved at all.
    #
    # Deliberately NOT using instrumentation.instrumented_call here yet —
    # that's CT-1.2.4's job (uniform instrumentation across all 5 agents
    # via the real Trace/active_trace machinery). This Step-level capture
    # is pipeline.py's own lightweight, pre-instrumentation bookkeeping,
    # same as it always was for input/output/sequence_index.
    if llm_client is not None:
        planner_result, planner_token_usage, planner_model_used = llm_based_plan_with_usage(
            query, llm_client
        )
        planner_out = planner_result.to_dict()
    else:
        planner_out = planner_agent({"query": query}, llm_client=None)
        planner_token_usage, planner_model_used = None, None

    run.steps.append(
        Step(
            "planner",
            idx,
            {"query": query},
            planner_out,
            token_usage=planner_token_usage,
            model_used=planner_model_used,
        )
    )
    idx += 1

    # 2. retriever — conditional on planner's routing decision
    retriever_out: Optional[dict] = None
    if planner_out["needs_policy_lookup"]:
        retriever_input = {"raw_query": planner_out["raw_query"]}
        if force_policy_id is not None:
            retriever_input["force_policy_id"] = force_policy_id
        retriever_out = retriever_agent(retriever_input)
        run.steps.append(Step("retriever", idx, retriever_input, retriever_out))
    idx += 1

    # 3. tool_caller — conditional on planner's routing decision
    tool_out: Optional[dict] = None
    if planner_out["needs_order_lookup"]:
        tool_input = dict(planner_out)
        if order_amounts is not None:
            tool_input["order_amounts"] = order_amounts
        if force_order_id is not None:
            tool_input["force_order_id"] = force_order_id
        if force_amount is not None:
            tool_input["force_amount"] = force_amount
        tool_out = tool_caller_agent(tool_input)
        run.steps.append(Step("tool_caller", idx, tool_input, tool_out))
    idx += 1

    # 4. critic — always runs
    critic_input = {
        **planner_out,
        "policy_id": retriever_out["policy_id"] if retriever_out else None,
        "category": retriever_out["category"] if retriever_out else None,
        "tool_result": tool_out["result"] if tool_out else None,
        "tool_error": tool_out["error"] if tool_out else None,
    }
    critic_out = critic_agent(critic_input, truncate_fields=truncate_fields)
    run.steps.append(Step("critic", idx, critic_input, critic_out))
    idx += 1

    # 5. executor — always runs
    executor_input = {
        **planner_out,
        "decision": critic_out["decision"],
        "reasoning": critic_out["reasoning"],
        "tool_result": tool_out["result"] if tool_out else None,
        "tool_error": tool_out["error"] if tool_out else None,
        "policy_text": retriever_out["policy_text"] if retriever_out else None,
    }
    executor_out = executor_agent(executor_input)
    run.steps.append(Step("executor", idx, executor_input, executor_out))

    run.final_output = executor_out
    return run
