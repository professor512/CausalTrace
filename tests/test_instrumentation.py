"""
Tests for the instrumentation interface (CT-1.2.1) and its integration
into the 5 toy-pipeline agents (CT-1.2.4).

As of CT-1.2.4, `planner_agent`, `retriever_agent`, `tool_caller_agent`,
`critic_agent`, and `executor_agent` are decorated with `@instrument(...)`
at their own definition sites in agents/*.py — this file exercises those
decorated functions directly (no re-decorating here) to prove the
integration is genuinely non-invasive and captures the right data.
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
    instrumented_call,
)


def test_decorator_is_noop_without_active_trace():
    query = "Where's my order #1042?"
    direct = planner_agent({"query": query})
    assert get_active_trace() is None
    assert direct["order_id"] == "1042"


def test_single_call_is_captured_with_expected_fields():
    query = "Where's my order #1042?"
    trace = Trace()
    with active_trace(trace):
        out = planner_agent({"query": query})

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
    assert isinstance(call.node_id, str) and len(call.node_id) == 36


def test_multiple_calls_get_increasing_sequence_index_and_sequential_edges():
    trace = Trace()
    with active_trace(trace):
        planner_out = planner_agent(
            {"query": "Can I return order #1042, a blender bought 10 days ago?"}
        )
        retriever_out = retriever_agent(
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


def test_tool_calls_extraction_hook_populates_node_tool_calls():
    trace = Trace()
    with active_trace(trace):
        tool_caller_agent(
            {
                "query_type": "order_status",
                "order_id": "1042",
                "raw_query": "Where's my order #1042?",
            }
        )

    call = trace.step("tool_caller")
    assert call is not None
    assert call.expected_output_schema == TOOL_CALLER_OUTPUT_SCHEMA
    assert len(call.tool_calls) == 1
    assert call.tool_calls[0]["tool_name"] == "get_order_status"
    assert call.tool_calls[0]["args"]["order_id"] == "1042"


def test_separate_traces_do_not_share_state():
    trace_a = Trace()
    trace_b = Trace()

    with active_trace(trace_a):
        planner_agent({"query": "Where's my order #1042?"})

    with active_trace(trace_b):
        planner_agent({"query": "What's your return policy on gift cards?"})
        planner_agent({"query": "Where's my order #1042?"})

    assert len(trace_a.calls) == 1
    assert len(trace_b.calls) == 2
    assert trace_a.run_id != trace_b.run_id


def test_retriever_force_policy_id_is_captured_verbatim_in_input():
    trace = Trace()
    with active_trace(trace):
        retriever_agent(
            {
                "raw_query": "Can I return order #1055, headphones bought 20 days ago?",
                "force_policy_id": "standard_30_day",
            }
        )
    call = trace.step("retriever")
    assert call.input["force_policy_id"] == "standard_30_day"
    assert call.output["policy_id"] == "standard_30_day"
