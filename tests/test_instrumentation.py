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

from agents.planner import planner_agent, PLANNER_OUTPUT_SCHEMA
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


if __name__ == "__main__":
    import sys as _sys
    _sys.exit(pytest.main([__file__, "-v"]))
