from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional

from critic import critic_agent, critic_agent_with_usage
from executor import executor_agent, executor_agent_with_usage
from planner import llm_based_plan_with_usage, planner_agent
from retriever import llm_based_retrieve_with_usage, retriever_agent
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

    # 1. planner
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

    # 2. retriever
    #
    # CT-1.6.2: mirrors the planner stage's pattern — when llm_client is
    # supplied, route through llm_based_retrieve_with_usage so this Step
    # captures real token_usage/model_used. force_policy_id (the CT-1.1.10
    # stale-retrieval injection hook) always takes priority over the LLM
    # path and stays fully deterministic — retrieve()'s own priority rule,
    # mirrored here so the injected-failure test still exercises exactly
    # the keyword-lookup code path it was designed to corrupt, regardless
    # of whether an llm_client happens to be passed.
    retriever_out: Optional[dict] = None
    retriever_token_usage, retriever_model_used = None, None
    if planner_out["needs_policy_lookup"]:
        retriever_input = {"raw_query": planner_out["raw_query"]}
        if force_policy_id is not None:
            retriever_input["force_policy_id"] = force_policy_id

        if llm_client is not None and force_policy_id is None:
            retriever_result, retriever_token_usage, retriever_model_used = (
                llm_based_retrieve_with_usage(planner_out["raw_query"], llm_client)
            )
            retriever_out = retriever_result.to_dict()
        else:
            retriever_out = retriever_agent(retriever_input)

        run.steps.append(
            Step(
                "retriever",
                idx,
                retriever_input,
                retriever_out,
                token_usage=retriever_token_usage,
                model_used=retriever_model_used,
            )
        )
    idx += 1

    # 3. tool_caller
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

    # 4. critic — always runs.
    #
    # CT-1.6.3: when llm_client is supplied, route through
    # critic_agent_with_usage so this Step captures real
    # token_usage/model_used. Unlike retriever's force_policy_id, there's
    # no priority conflict to resolve here — critic's `decision` (and
    # every field except `reasoning`) is computed identically by
    # evaluate() regardless of whether an llm_client is present, so
    # truncate_fields (CT-1.1.11's context-truncation injection hook)
    # keeps working unchanged either way.
    critic_input = {
        **planner_out,
        "policy_id": retriever_out["policy_id"] if retriever_out else None,
        "category": retriever_out["category"] if retriever_out else None,
        "tool_result": tool_out["result"] if tool_out else None,
        "tool_error": tool_out["error"] if tool_out else None,
    }
    if llm_client is not None:
        critic_out, critic_token_usage, critic_model_used = critic_agent_with_usage(
            critic_input, truncate_fields=truncate_fields, llm_client=llm_client
        )
    else:
        critic_out = critic_agent(critic_input, truncate_fields=truncate_fields)
        critic_token_usage, critic_model_used = None, None

    run.steps.append(
        Step(
            "critic",
            idx,
            critic_input,
            critic_out,
            token_usage=critic_token_usage,
            model_used=critic_model_used,
        )
    )
    idx += 1

    # 5. executor
    #
    # CT-1.6.4: when llm_client is supplied, route through
    # executor_agent_with_usage so this Step captures real
    # token_usage/model_used. Only the order_status/policy_question
    # branches inside executor.py ever actually call the LLM — the
    # return_eligibility (exact_match) and refund (schema_valid) branches
    # ignore llm_client entirely by construction, so golden-2/3/5 and
    # their CT-1.1.10/CT-1.1.11 failure-injected counterparts are
    # unaffected by whether llm_client is set here. `category` is threaded
    # through from retriever_out (when the retriever ran) solely so the
    # policy_question guardrail (executor.py's
    # `_validate_policy_question_text`) knows which keywords a rewrite
    # must retain; the templated path ignores it.
    executor_input = {
        **planner_out,
        "decision": critic_out["decision"],
        "reasoning": critic_out["reasoning"],
        "tool_result": tool_out["result"] if tool_out else None,
        "tool_error": tool_out["error"] if tool_out else None,
        "policy_text": retriever_out["policy_text"] if retriever_out else None,
        "category": retriever_out["category"] if retriever_out else None,
    }
    if llm_client is not None:
        executor_out, executor_token_usage, executor_model_used = executor_agent_with_usage(
            executor_input, llm_client=llm_client
        )
    else:
        executor_out = executor_agent(executor_input)
        executor_token_usage, executor_model_used = None, None

    run.steps.append(
        Step(
            "executor",
            idx,
            executor_input,
            executor_out,
            token_usage=executor_token_usage,
            model_used=executor_model_used,
        )
    )

    run.final_output = executor_out
    return run
