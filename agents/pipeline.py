"""
Pipeline orchestrator — CausalTrace toy pipeline (CT-1.1.6, wired for
instrumentation per CT-1.2.4).

CT-1.2.4 asks for instrumentation to be integrated into all 5 toy-pipeline
agents. Two call shapes exist in this codebase, and each needs a different
integration:

  1. The deterministic path (`planner_agent`, `retriever_agent`,
     `tool_caller_agent`, `critic_agent`, `executor_agent` called with
     `llm_client=None`) — each of these five functions is now decorated
     with `@instrument(...)` at its own definition site (see agents/*.py).
     They self-record into whatever Trace is active via `active_trace`,
     with zero help needed from this file. Non-invasive: called with no
     active trace (every existing unit test), they're pure passthroughs.

  2. The LLM-backed path (`llm_based_plan_with_usage`,
     `llm_based_retrieve_with_usage`, `critic_agent_with_usage`,
     `executor_agent_with_usage`) — these bypass the decorated
     `*_agent` functions entirely (that's the whole point: only the raw
     google-genai response carries real `token_usage`/`model_used`, and
     that response never survives into the `*_agent` functions' plain
     dict output). So *this* file wraps those calls in
     `instrumented_call(...)` directly, exactly the pattern prototyped in
     `tests/test_instrumentation.py`'s `_instrumented_llm_planner_agent`
     — promoted here from test scaffolding into the real orchestrator.

Either way, whether a node's real recording happens via the `@instrument`
decorator or via `instrumented_call` here, the result is the same: a
single `Trace`, one node per stage that actually ran, in order, with
sequential edges between them — built automatically whenever
`run_pipeline` executes inside a `with active_trace(trace):` block. With
no active trace (the default), this file's behavior, and every existing
`PipelineRun`/`Step`-based caller, is completely unchanged.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from critic import CRITIC_OUTPUT_SCHEMA, critic_agent, critic_agent_with_usage
from executor import EXECUTOR_OUTPUT_SCHEMA, executor_agent, executor_agent_with_usage
from planner import PLANNER_OUTPUT_SCHEMA, llm_based_plan_with_usage, planner_agent
from retriever import RETRIEVER_OUTPUT_SCHEMA, llm_based_retrieve_with_usage, retriever_agent
from tool_caller import TOOL_CALLER_OUTPUT_SCHEMA, tool_caller_agent

from instrumentation.instrument import Trace, get_active_trace, instrumented_call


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


def _capture_llm_stage(
    trace: Optional[Trace],
    agent_role: str,
    input_data: dict,
    schema: dict,
    llm_fn: Callable[[], tuple[dict, Optional[dict], Optional[str]]],
) -> tuple[dict, Optional[dict], Optional[str]]:
    """Runs `llm_fn` (which calls one of the `*_with_usage` helpers
    directly, bypassing the decorated `*_agent` function) and, if a trace
    is active, records it as a Node via `instrumented_call` — since
    `llm_fn` never goes through the `@instrument`-decorated agent
    function, nothing would self-record otherwise.

    `llm_fn` must return `(output_dict, token_usage, model_used)`.
    """
    if trace is None:
        return llm_fn()

    with instrumented_call(
        agent_role, input_data, expected_output_schema=schema
    ) as call:
        output, token_usage, model_used = llm_fn()
        call.set_output(output, token_usage=token_usage, model_used=model_used)
    return output, token_usage, model_used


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
    trace = get_active_trace()  # CT-1.2.4: None unless a `with active_trace(...)` is open

    # 1. planner
    if llm_client is not None:
        def _planner_llm_fn():
            result, token_usage, model_used = llm_based_plan_with_usage(query, llm_client)
            return result.to_dict(), token_usage, model_used

        planner_out, planner_token_usage, planner_model_used = _capture_llm_stage(
            trace, "planner", {"query": query}, PLANNER_OUTPUT_SCHEMA, _planner_llm_fn
        )
    else:
        # planner_agent is @instrument-decorated — self-records if a trace is active.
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

    # 2. retriever — force_policy_id (CT-1.1.10) always takes priority over
    # the LLM path and stays on the deterministic (self-recording) branch.
    retriever_out: Optional[dict] = None
    retriever_token_usage, retriever_model_used = None, None
    if planner_out["needs_policy_lookup"]:
        retriever_input = {"raw_query": planner_out["raw_query"]}
        if force_policy_id is not None:
            retriever_input["force_policy_id"] = force_policy_id

        if llm_client is not None and force_policy_id is None:
            def _retriever_llm_fn():
                result, token_usage, model_used = llm_based_retrieve_with_usage(
                    planner_out["raw_query"], llm_client
                )
                return result.to_dict(), token_usage, model_used

            retriever_out, retriever_token_usage, retriever_model_used = _capture_llm_stage(
                trace, "retriever", retriever_input, RETRIEVER_OUTPUT_SCHEMA, _retriever_llm_fn
            )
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

    # 3. tool_caller — deterministic-only, always self-records via its
    # decorator (with the extract_tool_calls hook wired at definition site).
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
    critic_input = {
        **planner_out,
        "policy_id": retriever_out["policy_id"] if retriever_out else None,
        "category": retriever_out["category"] if retriever_out else None,
        "tool_result": tool_out["result"] if tool_out else None,
        "tool_error": tool_out["error"] if tool_out else None,
    }
    # CT-1.5.2 finding F1: the truncation hook must be part of the node's
    # recorded input, otherwise a replay cannot tell the critic's view was
    # truncated. Only added when set, so non-injected traces are unchanged.
    if truncate_fields:
        critic_input["truncate_fields"] = list(truncate_fields)
    if llm_client is not None:
        def _critic_llm_fn():
            return critic_agent_with_usage(
                critic_input, truncate_fields=truncate_fields, llm_client=llm_client
            )

        critic_out, critic_token_usage, critic_model_used = _capture_llm_stage(
            trace, "critic", critic_input, CRITIC_OUTPUT_SCHEMA, _critic_llm_fn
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
        def _executor_llm_fn():
            return executor_agent_with_usage(executor_input, llm_client=llm_client)

        executor_out, executor_token_usage, executor_model_used = _capture_llm_stage(
            trace, "executor", executor_input, EXECUTOR_OUTPUT_SCHEMA, _executor_llm_fn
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
