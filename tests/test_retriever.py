"""Unit tests for retriever.py, including CT-1.6.2's LLM-backed path."""
import json
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
import jsonschema

from agents.retriever import (
    RETRIEVER_OUTPUT_SCHEMA,
    keyword_based_retrieve,
    llm_based_retrieve,
    llm_based_retrieve_with_usage,
    retrieve,
    retriever_agent,
)


class _FakeResponse:
    def __init__(self, text: str):
        self.text = text


class _FakeModels:
    def __init__(self, response_text: str):
        self._response_text = response_text

    def generate_content(self, model, contents, config=None):
        return _FakeResponse(self._response_text)


class FakeLLMClient:
    def __init__(self, response_text: str):
        self.models = _FakeModels(response_text)


# --------------------------------------------------------------------------
# Golden cases still pass with the deterministic path (unchanged behavior)
# --------------------------------------------------------------------------
def test_golden_2_blender_standard_policy():
    out = retriever_agent({"raw_query": "Can I return order #1042, a blender bought 10 days ago?"})
    assert out["policy_id"] == "standard_30_day"


def test_golden_3_headphones_electronics_policy():
    out = retriever_agent({"raw_query": "Can I return order #1055, headphones bought 20 days ago?"})
    assert out["policy_id"] == "electronics_14_day"


# --------------------------------------------------------------------------
# CT-1.6.2 — LLM-backed retrieval
# --------------------------------------------------------------------------
def test_llm_based_retrieve_uses_client_response():
    client = FakeLLMClient(json.dumps({"policy_id": "electronics_14_day"}))
    out = llm_based_retrieve("Can I return my headphones?", client)
    assert out.policy_id == "electronics_14_day"
    assert out.category == "electronics"
    assert out.matched_keywords == []
    assert out.match_score == 1.0


def test_llm_based_retrieve_falls_back_on_malformed_response():
    client = FakeLLMClient("not valid json")
    with pytest.warns(RuntimeWarning):
        out = llm_based_retrieve("Can I return order #1042, a blender bought 10 days ago?", client)
    # Falls back to the exact same result keyword_based_retrieve would give
    assert out == keyword_based_retrieve("Can I return order #1042, a blender bought 10 days ago?")


def test_llm_based_retrieve_falls_back_on_hallucinated_policy_id():
    """Model returns a policy_id that doesn't exist in the fixed corpus —
    must be treated as a failure, not trusted."""
    client = FakeLLMClient(json.dumps({"policy_id": "made_up_policy_that_does_not_exist"}))
    with pytest.warns(RuntimeWarning):
        out = llm_based_retrieve("What's your return policy on gift cards?", client)
    # Falls back to keyword-based, which correctly finds gift_cards_non_returnable
    assert out.policy_id == "gift_cards_non_returnable"


def test_llm_based_retrieve_with_usage_returns_token_counts():
    class _FakeUsageMetadata:
        def __init__(self, p, c, t):
            self.prompt_token_count = p
            self.candidates_token_count = c
            self.total_token_count = t

    class _FakeResponseWithUsage:
        def __init__(self, text, usage):
            self.text = text
            self.usage_metadata = usage

    class _FakeModelsWithUsage:
        def generate_content(self, model, contents, config=None):
            return _FakeResponseWithUsage(
                json.dumps({"policy_id": "standard_30_day"}),
                _FakeUsageMetadata(30, 5, 35),
            )

    class _FakeClientWithUsage:
        def __init__(self):
            self.models = _FakeModelsWithUsage()

    result, token_usage, model_used = llm_based_retrieve_with_usage(
        "Can I return this?", _FakeClientWithUsage()
    )
    assert result.policy_id == "standard_30_day"
    assert token_usage == {"prompt_tokens": 30, "completion_tokens": 5, "total_tokens": 35}
    assert model_used == "gemini-3.5-flash-lite"


def test_retrieve_router_defaults_to_keyword_based_without_llm_client():
    out = retrieve("What's your return policy on gift cards?")
    assert out.policy_id == "gift_cards_non_returnable"


def test_retrieve_router_uses_llm_when_client_supplied():
    client = FakeLLMClient(json.dumps({"policy_id": "electronics_14_day"}))
    out = retrieve("some ambiguous query", llm_client=client)
    assert out.policy_id == "electronics_14_day"


def test_force_policy_id_takes_priority_over_llm_client():
    """CT-1.1.10 injection hook must win even when an llm_client is passed."""
    client = FakeLLMClient(json.dumps({"policy_id": "electronics_14_day"}))
    out = retrieve(
        "Can I return order #1055, headphones bought 20 days ago?",
        force_policy_id="standard_30_day",
        llm_client=client,
    )
    assert out.policy_id == "standard_30_day"


def test_retriever_agent_llm_client_passthrough():
    client = FakeLLMClient(json.dumps({"policy_id": "gift_cards_non_returnable"}))
    out = retriever_agent({"raw_query": "gift card question"}, llm_client=client)
    assert out["policy_id"] == "gift_cards_non_returnable"


def test_retriever_agent_defaults_to_deterministic_without_llm_client():
    out = retriever_agent({"raw_query": "Can I return order #1042, a blender bought 10 days ago?"})
    assert out["policy_id"] == "standard_30_day"


# --------------------------------------------------------------------------
# Schema conformance — LLM path output must still validate against the
# same RETRIEVER_OUTPUT_SCHEMA as the keyword path.
# --------------------------------------------------------------------------
def test_llm_based_retrieve_output_matches_schema():
    client = FakeLLMClient(json.dumps({"policy_id": "standard_30_day"}))
    out = llm_based_retrieve("some query", client)
    jsonschema.validate(instance=out.to_dict(), schema=RETRIEVER_OUTPUT_SCHEMA)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
