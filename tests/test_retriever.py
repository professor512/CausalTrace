"""
Unit tests for the retriever agent (CT-1.1.2).

Covers, per CausalTrace_Toy_Pipeline_Test_Cases.md:
  - §2 golden cases that exercise the retriever (golden-2, golden-3, golden-4)
  - §3 the CT-1.1.10 stale-retrieval injected failure
  - RETRIEVER_OUTPUT_SCHEMA conformance (feeds Node.expected_output_schema,
    CausalTrace_Data_Model.md §5) — this is the CT-1.2.5-style check that
    instrumentation output would actually be schema-valid.

Run with:
    pytest tests/test_retriever.py -v
"""

import jsonschema
import pytest

from agents.retriever import (
    RETRIEVER_OUTPUT_SCHEMA,
    keyword_based_retrieve,
    retriever_agent,
)


# --------------------------------------------------------------------------
# Golden cases (CausalTrace_Toy_Pipeline_Test_Cases.md §2)
# --------------------------------------------------------------------------

def test_golden_2_blender_standard_policy():
    """golden-2: blender, no electronics keyword -> standard 30-day policy."""
    out = retriever_agent(
        {"raw_query": "Can I return order #1042, a blender bought 10 days ago?"}
    )
    assert out["policy_id"] == "standard_30_day"


def test_golden_3_headphones_electronics_policy():
    """golden-3: headphones -> electronics 14-day exception, not standard."""
    out = retriever_agent(
        {"raw_query": "Can I return order #1055, headphones bought 20 days ago?"}
    )
    assert out["policy_id"] == "electronics_14_day"
    assert "headphones" in out["matched_keywords"] or "headphone" in out["matched_keywords"]


def test_golden_4_gift_card_policy():
    """golden-4: gift card query -> gift_cards_non_returnable, no order needed."""
    out = retriever_agent({"raw_query": "What's your return policy on gift cards?"})
    assert out["policy_id"] == "gift_cards_non_returnable"


# --------------------------------------------------------------------------
# Injected failure: CT-1.1.10 stale retrieval
# --------------------------------------------------------------------------

def test_stale_retrieval_injection_forces_wrong_policy():
    """CT-1.1.10: force_policy_id overrides the correct electronics match,
    reproducing the scenario where retriever hands critic the wrong policy
    and the pipeline wrongly approves an out-of-window return."""
    query = "Can I return order #1055, headphones bought 20 days ago?"

    correct = retriever_agent({"raw_query": query})
    assert correct["policy_id"] == "electronics_14_day"

    corrupted = retriever_agent(
        {"raw_query": query, "force_policy_id": "standard_30_day"}
    )
    assert corrupted["policy_id"] == "standard_30_day"
    assert corrupted["policy_id"] != correct["policy_id"]


# --------------------------------------------------------------------------
# Schema conformance (Node.expected_output_schema, CausalTrace_Data_Model.md §5)
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "query",
    [
        "Can I return order #1042, a blender bought 10 days ago?",
        "Can I return order #1055, headphones bought 20 days ago?",
        "What's your return policy on gift cards?",
        "asdkjalskdj random text with no keywords at all",
    ],
)
def test_output_matches_schema(query):
    out = retriever_agent({"raw_query": query})
    jsonschema.validate(instance=out, schema=RETRIEVER_OUTPUT_SCHEMA)


# --------------------------------------------------------------------------
# Fallback / edge-case behavior
# --------------------------------------------------------------------------

def test_no_keyword_match_falls_back_to_standard_policy():
    out = retriever_agent({"raw_query": "hello there, quick question"})
    assert out["policy_id"] == "standard_30_day"
    assert out["match_score"] == 0.0
    assert out["matched_keywords"] == []


def test_force_policy_id_bypasses_scoring_entirely():
    """Even a query with strong electronics signal should honor an explicit
    override, since that's the whole point of the failure-injection hook."""
    out = retriever_agent(
        {
            "raw_query": "headphones electronics charger laptop",
            "force_policy_id": "gift_cards_non_returnable",
        }
    )
    assert out["policy_id"] == "gift_cards_non_returnable"


def test_direct_function_call_without_agent_wrapper():
    """keyword_based_retrieve should be usable directly, not just via the
    dict-in/dict-out agent interface."""
    result = keyword_based_retrieve("What's your return policy on gift cards?")
    assert result.policy_id == "gift_cards_non_returnable"
    assert result.category == "gift_card"
