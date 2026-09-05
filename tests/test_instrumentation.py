"""
Tests for the instrumentation interface (CT-1.2.1).

These exercise `instrument` / `active_trace` / `instrumented_call` against
the *real* toy-pipeline agents (planner, retriever) rather than fakes, to
prove the interface is genuinely non-invasive: the same `planner_agent`
imported from `agents/planner.py`, undecorated at the source, can be wrapped
here and produces identical output to calling it directly.

CT-1.2.4 ("integrate instrumentation into all 5 toy pipeline agents") is
where the real modules get `@instrument` applied at their definition site —
this file proves the mechanism works first.
"""

from __future__ import annotations

import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from agents.planner import (
    planner_agent,
    llm_based_plan_with_usage,
    PLANNER_OUTPUT_SCHEMA,
)
from agents.retriever import retriever_agent, RETRIEVER_OUTPUT_SCHEMA
from agents.tool_caller import tool_caller_agent, TOOL_CALLER_OUTPUT_SCHEMA

from instrumentation.instrument import (
    Trace,
    active_trace,
    get_active_trace,
    instrument,
    instrumented_call,
)


# Decorated versions of the real agent functions — mirrors what CT-1.2.4
# will do inline in each agents/*.py module.
instrumented_planner_agent = instrument(
    "planner", PLANNER_OUTPUT_SCHEMA
)(planner_agent)

instrumented_retriever_agent = instrument(
    "retriever", RETRIEVER_OUTPUT_SCHEMA
)(retriever_agent)

instrumented_tool_caller_agent = instrument(
    "tool_caller",
    TOOL_CALLER_OUTPUT_SCHEMA,
    extract_tool_calls=lambda out: [
        {"tool_name": out["tool_name"], "args": out["args"], "mocked_result": out["result"]}
    ],
)(tool_caller_agent)


# --------------------------------------------------------------------------
# Non-invasiveness: no active trace -> pure passthrough, identical output.
# --------------------------------------------------------------------------
def test_decorator_is_noop_without_active_trace():
    query = "Where's my order #1042?"
    direct = planner_agent({"query": query})
    wrapped = instrumented_planner_agent({"query": query})
    assert wrapped == direct
    assert get_active_trace() is None


def test_decorator_does_not_change_return_value_with_active_trace():
    query = "Where's my order #1042?"
    direct = planner_agent({"query": query})

    trace = Trace()
    with active_trace(trace):
        wrapped = instrumented_planner_agent({"query": query})

    assert wrapped == direct


# --------------------------------------------------------------------------
# Capture correctness: input/output/schema/timing/sequence_index/edges.
# --------------------------------------------------------------------------
def test_single_call_is_captured_with_expected_fields():
    query = "Where's my order #1042?"
    trace = Trace()
    with active_trace(trace):
        out = instrumented_planner_agent({"query": query})

    assert len(trace.calls) == 1
    call = trace.calls[0]

    assert call.agent_role == "planner"
    assert call.sequence_index == 0
    assert call.input == {"query": query}
    assert call.output == out
    assert call.expected_output_schema == PLANNER_OUTPUT_SCHEMA
    assert call.tool_calls == []
    assert call.token_usage is None
    assert call.parent_node_id is None
    assert call.latency_ms >= 0
    assert call.started_at <= call.completed_at
    # node_id is a real UUID string, stable/unique
    assert isinstance(call.node_id, str) and len(call.node_id) == 36


def test_multiple_calls_get_increasing_sequence_index_and_sequential_edges():
    trace = Trace()
    with active_trace(trace):
        planner_out = instrumented_planner_agent(
            {"query": "Can I return order #1042, a blender bought 10 days ago?"}
        )
        retriever_out = instrumented_retriever_agent(
            {"raw_query": planner_out["raw_query"]}
        )

    assert [c.agent_role for c in trace.calls] == ["planner", "retriever"]
    assert [c.sequence_index for c in trace.calls] == [0, 1]

    planner_node, retriever_node = trace.calls
    assert planner_node.parent_node_id is None
    assert retriever_node.parent_node_id == planner_node.node_id

    assert len(trace.edges) == 1
    edge = trace.edges[0]
    assert edge.source_node_id == planner_node.node_id
    assert edge.target_node_id == retriever_node.node_id
    assert edge.edge_type == "sequential"


def test_trace_step_accessor_finds_call_by_agent_role():
    trace = Trace()
    with active_trace(trace):
        instrumented_planner_agent({"query": "Where's my order #1042?"})

    assert trace.step("planner") is not None
    assert trace.step("retriever") is None


# --------------------------------------------------------------------------
# extract_tool_calls hook (tool_caller.py's tool_calls -> Node.tool_calls).
# --------------------------------------------------------------------------
def test_tool_calls_extraction_hook_populates_node_tool_calls():
    trace = Trace()
    with active_trace(trace):
        instrumented_tool_caller_agent(
            {
                "query_type": "order_status",
                "order_id": "1042",
                "raw_query": "Where's my order #1042?",
            }
        )

    call = trace.step("tool_caller")
    assert call is not None
    assert len(call.tool_calls) == 1
    assert call.tool_calls[0]["tool_name"] == "get_order_status"
    assert call.tool_calls[0]["args"]["order_id"] == "1042"


# --------------------------------------------------------------------------
# Two separate `with active_trace(...)` blocks (e.g. two different runs)
# don't bleed into each other.
# --------------------------------------------------------------------------
def test_separate_traces_do_not_share_state():
    trace_a = Trace()
    trace_b = Trace()

    with active_trace(trace_a):
        instrumented_planner_agent({"query": "Where's my order #1042?"})

    with active_trace(trace_b):
        instrumented_planner_agent({"query": "What's your return policy on gift cards?"})
        instrumented_planner_agent({"query": "Where's my order #1042?"})

    assert len(trace_a.calls) == 1
    assert len(trace_b.calls) == 2
    assert trace_a.run_id != trace_b.run_id


def test_nested_active_trace_restores_previous_on_exit():
    outer = Trace()
    inner = Trace()

    with active_trace(outer):
        instrumented_planner_agent({"query": "Where's my order #1042?"})
        with active_trace(inner):
            instrumented_planner_agent({"query": "Where's my order #1042?"})
        assert get_active_trace() is outer
        instrumented_planner_agent({"query": "Where's my order #1042?"})

    assert get_active_trace() is None
    assert len(outer.calls) == 2
    assert len(inner.calls) == 1


# --------------------------------------------------------------------------
# instrumented_call — context-manager alternative for ad-hoc call sites.
# --------------------------------------------------------------------------
def test_instrumented_call_context_manager_records_like_decorator():
    query = "Where's my order #1042?"
    trace = Trace()
    with active_trace(trace):
        with instrumented_call(
            "planner", {"query": query}, expected_output_schema=PLANNER_OUTPUT_SCHEMA
        ) as call:
            out = planner_agent({"query": query})
            call.set_output(out)

    assert len(trace.calls) == 1
    assert trace.calls[0].output == out
    assert trace.calls[0].expected_output_schema == PLANNER_OUTPUT_SCHEMA


def test_instrumented_call_records_nothing_if_output_never_set():
    trace = Trace()
    with active_trace(trace):
        with instrumented_call("planner", {"query": "x"}):
            pass  # caller never calls call.set_output(...)

    assert trace.calls == []


def test_instrumented_call_records_nothing_on_exception():
    trace = Trace()
    with active_trace(trace):
        with pytest.raises(ValueError):
            with instrumented_call("planner", {"query": "x"}) as call:
                call.set_output({"partial": True})
                raise ValueError("boom")

    assert trace.calls == []


def test_instrumented_call_is_noop_without_active_trace():
    with instrumented_call("planner", {"query": "x"}) as call:
        call.set_output({"ok": True})
    assert get_active_trace() is None


# --------------------------------------------------------------------------
# Trace.to_dict() shape sanity check (feeds CT-1.3.3's persistence layer).
# --------------------------------------------------------------------------
def test_trace_to_dict_shape():
    trace = Trace()
    with active_trace(trace):
        instrumented_planner_agent({"query": "Where's my order #1042?"})

    d = trace.to_dict()
    assert set(d.keys()) == {"run_id", "nodes", "edges"}
    assert len(d["nodes"]) == 1
    assert d["nodes"][0]["agent_role"] == "planner"


# --------------------------------------------------------------------------
# Wiring the LLM-backed planner path: capturing real token_usage/model_used
# instead of None. `instrument`/`extract_token_usage` can't see this data
# because it lives on the *raw* Gemini response, not on planner_agent()'s
# plain output dict — so this uses `instrumented_call` directly around
# `llm_based_plan_with_usage` (agents/planner.py), which surfaces the raw
# response's usage_metadata before it's discarded.
#
# No live Gemini call happens here — `_FakeResponseWithUsage` mimics the
# shape of a real google-genai response (`.text` + `.usage_metadata` with
# `prompt_token_count`/`candidates_token_count`/`total_token_count`), same
# pattern tests/test_planner.py already uses for FakeLLMClient. A real
# client (api/config/llm_client.py's `client`) is a drop-in swap for
# `_FakeLLMClientWithUsage` below — same `.models.generate_content(...)`
# shape — but requires GEMINI_API_KEY and network access this sandbox
# doesn't have.
# --------------------------------------------------------------------------
import json as _json


class _FakeUsageMetadata:
    def __init__(self, prompt_tokens, completion_tokens, total_tokens):
        self.prompt_token_count = prompt_tokens
        self.candidates_token_count = completion_tokens
        self.total_token_count = total_tokens


class _FakeResponseWithUsage:
    def __init__(self, text: str, usage_metadata):
        self.text = text
        self.usage_metadata = usage_metadata


class _FakeModelsWithUsage:
    def __init__(self, response_text: str, usage_metadata):
        self._response_text = response_text
        self._usage_metadata = usage_metadata

    def generate_content(self, model, contents, config=None):
        return _FakeResponseWithUsage(self._response_text, self._usage_metadata)


class _FakeLLMClientWithUsage:
    """Same `.models.generate_content(...)` shape as `google.genai.Client`
    (api/config/llm_client.py), plus a realistic `usage_metadata` on the
    response — the one thing tests/test_planner.py's plain FakeLLMClient
    doesn't bother modeling, since it doesn't need to."""

    def __init__(self, response_text: str, prompt_tokens=42, completion_tokens=8, total_tokens=50):
        usage = _FakeUsageMetadata(prompt_tokens, completion_tokens, total_tokens)
        self.models = _FakeModelsWithUsage(response_text, usage)


def _instrumented_llm_planner_agent(input_data: dict, llm_client) -> dict:
    """CT-1.2.4-style integration example: wraps the planner's LLM path so
    the recorded Node carries real token_usage/model_used, not just None.
    Deliberately lives in test code (not agents/planner.py or
    instrumentation/instrument.py) so instrumentation and agent logic stay
    decoupled per architecture doc §9's "no layer imports another layer's
    internals" — this glue function is what CT-1.2.4's real integration
    point would look like."""
    query = input_data["query"]
    with instrumented_call(
        "planner", input_data, expected_output_schema=PLANNER_OUTPUT_SCHEMA
    ) as call:
        result, token_usage, model_used = llm_based_plan_with_usage(query, llm_client)
        output = result.to_dict()
        call.set_output(output, token_usage=token_usage, model_used=model_used)
    return output


def test_llm_wiring_captures_real_token_usage_and_model():
    query = "Where's my order #1042?"
    fake_json = _json.dumps(
        {
            "query_type": "order_status",
            "needs_order_lookup": True,
            "needs_policy_lookup": False,
            "order_id": "1042",
        }
    )
    client = _FakeLLMClientWithUsage(
        fake_json, prompt_tokens=42, completion_tokens=8, total_tokens=50
    )

    trace = Trace()
    with active_trace(trace):
        out = _instrumented_llm_planner_agent({"query": query}, client)

    assert out["query_type"] == "order_status"

    call = trace.step("planner")
    assert call is not None
    assert call.token_usage == {
        "prompt_tokens": 42,
        "completion_tokens": 8,
        "total_tokens": 50,
    }
    assert call.model_used == "gemini-3.5-flash-lite"  # COUNTERFACTUAL_MODEL fallback constant
    assert call.output == out


def test_llm_wiring_falls_back_gracefully_with_no_token_usage():
    """When the LLM call fails and llm_based_plan_with_usage falls back to
    the rule-based planner, token_usage should be None (nothing was
    billed) but model_used should still reflect what was attempted, and
    the pipeline should keep working — no exception, no missing node."""
    query = "Where's my order #1042?"
    client = _FakeLLMClientWithUsage("this is not valid json")

    trace = Trace()
    with active_trace(trace), pytest.warns(RuntimeWarning):
        out = _instrumented_llm_planner_agent({"query": query}, client)

    call = trace.step("planner")
    assert call is not None
    assert call.token_usage is None
    assert call.model_used == "gemini-3.5-flash-lite"
    # fell back to rule-based routing, still produced a correct answer
    assert out["query_type"] == "order_status"
    assert out["order_id"] == "1042"


if __name__ == "__main__":
    import sys as _sys
    _sys.exit(pytest.main([__file__, "-v"]))
