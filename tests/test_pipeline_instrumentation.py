"""
CT-1.2.4 — Integrate instrumentation into all 5 toy pipeline agents.

This is the actual deliverable test for CT-1.2.4: running the real
orchestrator (`agents.pipeline.run_pipeline`) inside a
`with active_trace(trace):` block must produce a complete, correctly
structured `Trace` — one Node per agent that actually ran, in order,
linked by sequential Edges — for every golden and injected-failure case,
under both the deterministic path (no llm_client) and the LLM-backed path
(CT-1.6.*), where real per-node `token_usage`/`model_used` must also be
captured.

With no active trace, run_pipeline's behavior (the PipelineRun/Step
contract every other test file depends on) must be completely unchanged —
CT-1.2.4 is additive instrumentation, not a rewrite of the orchestrator's
public behavior.
"""
from __future__ import annotations

import json
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "agents")))

import pytest

from pipeline import run_pipeline
from planner import rule_based_plan
from retriever import keyword_based_retrieve
from instrumentation.instrument import Trace, active_trace, get_active_trace


# --------------------------------------------------------------------------
# Fake LLM client (mirrors tests/test_pipeline_llm_regression.py's "smart"
# client: routes by each agent's distinctive prompt marker text, and
# answers using the same deterministic logic the non-LLM path would use,
# so the *routing* (which stages run) stays query-dependent and correct
# even though the actual answer comes via the LLM path).
# --------------------------------------------------------------------------
class _FakeUsageMetadata:
    def __init__(self, p=10, c=5, t=15):
        self.prompt_token_count = p
        self.candidates_token_count = c
        self.total_token_count = t


class _FakeResponse:
    def __init__(self, text: str):
        self.text = text
        self.usage_metadata = _FakeUsageMetadata()


def _extract_query(contents: str) -> str:
    import re
    match = re.search(r'Customer query: "(.*)"', contents)
    return match.group(1) if match else ""


class _AlwaysValidFakeModels:
    def generate_content(self, model, contents, config=None):
        if "planner agent" in contents:
            result = rule_based_plan(_extract_query(contents))
            return _FakeResponse(json.dumps({
                "query_type": result.query_type.value,
                "needs_order_lookup": result.needs_order_lookup,
                "needs_policy_lookup": result.needs_policy_lookup,
                "order_id": result.order_id,
            }))
        if "retriever agent" in contents:
            policy_id = keyword_based_retrieve(_extract_query(contents)).policy_id
            return _FakeResponse(json.dumps({"policy_id": policy_id}))
        if "Order ID:" in contents and "Status:" in contents:
            return _FakeResponse("Your order #1042 (blender) is currently: delivered.")
        # critic reasoning rewrite / policy-question rewrite / anything
        # else — any short sentence is fine for this file's purposes.
        return _FakeResponse("Reviewed and confirmed.")


class FakeLLMClient:
    def __init__(self):
        self.models = _AlwaysValidFakeModels()


# --------------------------------------------------------------------------
# Deterministic path — golden + injected cases
# --------------------------------------------------------------------------
GOLDEN_CASES = [
    ("golden-1", "Where's my order #1042?", {}, ["planner", "tool_caller", "critic", "executor"]),
    ("golden-2", "Can I return order #1042, a blender bought 10 days ago?", {},
     ["planner", "retriever", "tool_caller", "critic", "executor"]),
    ("golden-3", "Can I return order #1055, headphones bought 20 days ago?", {},
     ["planner", "retriever", "tool_caller", "critic", "executor"]),
    ("golden-4", "What's your return policy on gift cards?", {}, ["planner", "retriever", "critic", "executor"]),
    ("golden-5", "Refund order #1042, I already confirmed eligibility.", {},
     ["planner", "tool_caller", "critic", "executor"]),
]


@pytest.mark.parametrize("case_id,query,kwargs,expected_roles", GOLDEN_CASES, ids=[c[0] for c in GOLDEN_CASES])
def test_trace_captures_every_stage_that_ran(case_id, query, kwargs, expected_roles):
    trace = Trace()
    with active_trace(trace):
        run = run_pipeline(query, **kwargs)

    assert [c.agent_role for c in trace.calls] == expected_roles
    assert [c.sequence_index for c in trace.calls] == list(range(len(expected_roles)))
    # every node's output matches the corresponding Step's output exactly
    for role in expected_roles:
        step = run.step(role)
        node = trace.step(role)
        assert step is not None and node is not None
        assert node.output == step.output
        assert node.expected_output_schema is not None


def test_trace_edges_are_sequential_and_link_consecutive_nodes():
    trace = Trace()
    with active_trace(trace):
        run_pipeline("Can I return order #1042, a blender bought 10 days ago?")

    assert len(trace.edges) == len(trace.calls) - 1
    for i, edge in enumerate(trace.edges):
        assert edge.source_node_id == trace.calls[i].node_id
        assert edge.target_node_id == trace.calls[i + 1].node_id
        assert edge.edge_type == "sequential"
    assert trace.calls[0].parent_node_id is None
    for i in range(1, len(trace.calls)):
        assert trace.calls[i].parent_node_id == trace.calls[i - 1].node_id


def test_trace_tool_caller_node_has_tool_calls_populated():
    trace = Trace()
    with active_trace(trace):
        run_pipeline("Where's my order #1042?")

    tc_node = trace.step("tool_caller")
    assert tc_node is not None
    assert len(tc_node.tool_calls) == 1
    assert tc_node.tool_calls[0]["tool_name"] == "get_order_status"
    assert tc_node.tool_calls[0]["mocked_result"]["order_id"] == "1042"

    # every non-tool_caller node has an empty tool_calls list, not None
    for node in trace.calls:
        if node.agent_role != "tool_caller":
            assert node.tool_calls == []


def test_trace_deterministic_nodes_have_no_token_usage():
    trace = Trace()
    with active_trace(trace):
        run_pipeline("Where's my order #1042?")

    for node in trace.calls:
        assert node.token_usage is None
        assert node.model_used is None


# --------------------------------------------------------------------------
# Injected-failure cases — the trace must still be built correctly and
# must carry the corrupted input/output, since that's exactly what the
# (future) causal engine will replay against.
# --------------------------------------------------------------------------
def test_trace_captures_injected_hallucinated_tool_arg():
    trace = Trace()
    with active_trace(trace):
        run_pipeline("Where's my order #1042?", force_order_id="1099")

    tc_node = trace.step("tool_caller")
    assert tc_node.input["force_order_id"] == "1099"
    assert tc_node.output["args"]["order_id"] == "1099"
    assert tc_node.tool_calls[0]["args"]["order_id"] == "1099"


def test_trace_captures_injected_schema_mismatch():
    """CT-1.1.9: tool_caller is forced to call issue_refund with a
    non-numeric amount. The trace must still record a complete
    tool_caller node — carrying the malformed arg verbatim in `input`
    and `tool_calls`, and the resulting error in `output` — rather than
    the run failing to produce a node at all. This is exactly what the
    (future) causal engine's schema-constrained replay (CT-2.1.2) needs
    to detect and correct against."""
    trace = Trace()
    with active_trace(trace):
        run_pipeline(
            "Refund order #1042, I already confirmed eligibility.",
            force_amount="49.99 dollars",
        )

    tc_node = trace.step("tool_caller")
    assert tc_node is not None
    assert tc_node.input["force_amount"] == "49.99 dollars"
    assert tc_node.output["args"]["amount"] == "49.99 dollars"
    assert tc_node.output["result"] is None
    assert tc_node.output["error"] is not None
    assert tc_node.tool_calls[0]["args"]["amount"] == "49.99 dollars"
    assert tc_node.tool_calls[0]["mocked_result"] is None


def test_trace_captures_injected_stale_retrieval():
    trace = Trace()
    with active_trace(trace):
        run_pipeline(
            "Can I return order #1055, headphones bought 20 days ago?",
            force_policy_id="standard_30_day",
        )

    ret_node = trace.step("retriever")
    assert ret_node.input["force_policy_id"] == "standard_30_day"
    assert ret_node.output["policy_id"] == "standard_30_day"


def test_trace_captures_injected_context_truncation():
    trace = Trace()
    with active_trace(trace):
        run_pipeline(
            "Can I return order #1042, a blender bought 10 days ago?",
            truncate_fields=["order_date", "status"],
        )

    critic_node = trace.step("critic")
    assert critic_node.output["used_fallback"] is True


# --------------------------------------------------------------------------
# LLM-backed path — real token_usage/model_used must land on the Node,
# not just the Step, captured via instrumented_call around the
# *_with_usage helpers (agents/pipeline.py's `_capture_llm_stage`).
# --------------------------------------------------------------------------
def test_trace_llm_path_captures_real_token_usage_per_node():
    trace = Trace()
    client = FakeLLMClient()
    with active_trace(trace):
        run = run_pipeline("Where's my order #1042?", llm_client=client)

    planner_node = trace.step("planner")
    assert planner_node.token_usage == {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    assert planner_node.model_used == "gemini-3.5-flash-lite"
    assert planner_node.output == run.step("planner").output

    # tool_caller has no LLM role (CT-1.6.6) — deterministic, no usage
    tc_node = trace.step("tool_caller")
    assert tc_node.token_usage is None


def test_trace_llm_path_node_count_matches_step_count():
    trace = Trace()
    client = FakeLLMClient()
    with active_trace(trace):
        run = run_pipeline(
            "Can I return order #1042, a blender bought 10 days ago?", llm_client=client
        )

    assert [c.agent_role for c in trace.calls] == [s.agent_role for s in run.steps]
    assert len(trace.calls) == len(run.steps) == 5


# --------------------------------------------------------------------------
# Non-invasiveness — with no active trace, run_pipeline behaves exactly as
# every pre-CT-1.2.4 test (tests/test_pipeline.py etc.) already expects.
# --------------------------------------------------------------------------
def test_run_pipeline_unaffected_when_no_trace_is_active():
    assert get_active_trace() is None
    run = run_pipeline("Where's my order #1042?")
    assert run.final_output["response_text"] == "Your order #1042 (blender) is currently: delivered."
    assert [s.agent_role for s in run.steps] == ["planner", "tool_caller", "critic", "executor"]
