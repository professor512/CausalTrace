"""
Unit tests for the planner agent (CT-1.1.1).

Asserts planner routing against the 5 golden test cases defined in
CausalTrace_Toy_Pipeline_Test_Cases.md §2. This does not exercise the full
pipeline (other agents aren't built yet) — it only checks that the planner
produces the routing decision each golden case expects.
"""

import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from agents.planner import planner_agent, PLANNER_OUTPUT_SCHEMA, QueryType


def test_golden_1_order_status():
    out = planner_agent({"query": "Where's my order #1042?"})
    assert out["query_type"] == QueryType.ORDER_STATUS.value
    assert out["needs_order_lookup"] is True
    assert out["needs_policy_lookup"] is False
    assert out["order_id"] == "1042"


def test_golden_2_return_eligibility_standard():
    out = planner_agent(
        {"query": "Can I return order #1042, a blender bought 10 days ago?"}
    )
    assert out["query_type"] == QueryType.RETURN_ELIGIBILITY.value
    assert out["needs_order_lookup"] is True
    assert out["needs_policy_lookup"] is True
    assert out["order_id"] == "1042"


def test_golden_3_return_eligibility_electronics():
    out = planner_agent(
        {"query": "Can I return order #1055, headphones bought 20 days ago?"}
    )
    assert out["query_type"] == QueryType.RETURN_ELIGIBILITY.value
    assert out["needs_order_lookup"] is True
    assert out["needs_policy_lookup"] is True
    assert out["order_id"] == "1055"


def test_golden_4_policy_question_no_order():
    out = planner_agent({"query": "What's your return policy on gift cards?"})
    assert out["query_type"] == QueryType.POLICY_QUESTION.value
    assert out["needs_order_lookup"] is False
    assert out["needs_policy_lookup"] is True
    assert out["order_id"] is None


def test_golden_5_refund():
    out = planner_agent(
        {"query": "Refund order #1042, I already confirmed eligibility."}
    )
    assert out["query_type"] == QueryType.REFUND.value
    assert out["needs_order_lookup"] is True
    assert out["needs_policy_lookup"] is False
    assert out["order_id"] == "1042"


def test_output_matches_schema_keys():
    out = planner_agent({"query": "Where's my order #1042?"})
    assert set(out.keys()) == set(PLANNER_OUTPUT_SCHEMA["properties"].keys())


def test_unknown_query_falls_back_gracefully():
    out = planner_agent({"query": "hello there"})
    assert out["query_type"] == QueryType.UNKNOWN.value
    assert out["order_id"] is None
