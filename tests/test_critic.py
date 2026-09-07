"""Unit tests for critic.py, including CT-1.6.3's LLM-phrased reasoning."""
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from agents.critic import (
    critic_agent,
    critic_agent_with_usage,
    llm_phrase_reasoning,
    llm_phrase_reasoning_with_usage,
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


_GOLDEN_2_INPUT = {
    "query_type": "return_eligibility",
    "order_id": "1042",
    "raw_query": "Can I return order #1042, a blender bought 10 days ago?",
    "policy_id": "standard_30_day",
    "category": "standard",
    "tool_result": {"order_id": "1042", "item": "blender", "order_date": "2026-08-06", "status": "delivered"},
    "tool_error": None,
}


# --------------------------------------------------------------------------
# Baseline (no llm_client): decision/window/days must be byte-identical to
# pre-CT-1.6.3 behavior — these are the fields blame scoring and 3 of the
# 4 injected-failure tests key off directly.
# --------------------------------------------------------------------------
def test_golden_2_decision_unaffected_without_llm_client():
    out = critic_agent(_GOLDEN_2_INPUT)
    assert out["decision"] == "eligible"
    assert out["days_since_order"] == 10
    assert out["return_window_days"] == 30.0
    assert out["reasoning"] == "10 day(s) since purchase vs a 30-day window for policy 'standard_30_day'"


# --------------------------------------------------------------------------
# CT-1.6.3 — LLM-phrased reasoning
# --------------------------------------------------------------------------
def test_llm_phrase_reasoning_rewrites_text():
    client = FakeLLMClient("This order is within the 30-day return window, so it's eligible.")
    out = llm_phrase_reasoning("eligible", "10 day(s) since purchase vs a 30-day window", client)
    assert out == "This order is within the 30-day return window, so it's eligible."


def test_critic_agent_with_llm_client_only_changes_reasoning():
    """The whole point of CT-1.6.3: decision/return_window_days/
    days_since_order/used_fallback must be identical with or without
    llm_client — only reasoning's text should differ."""
    client = FakeLLMClient("Purchased 10 days ago, well within the standard 30-day window.")

    baseline = critic_agent(_GOLDEN_2_INPUT)
    with_llm = critic_agent(_GOLDEN_2_INPUT, llm_client=client)

    assert with_llm["decision"] == baseline["decision"] == "eligible"
    assert with_llm["return_window_days"] == baseline["return_window_days"]
    assert with_llm["days_since_order"] == baseline["days_since_order"]
    assert with_llm["used_fallback"] == baseline["used_fallback"]
    # reasoning is the ONE field allowed to differ
    assert with_llm["reasoning"] != baseline["reasoning"]
    assert with_llm["reasoning"] == "Purchased 10 days ago, well within the standard 30-day window."


def test_llm_phrase_reasoning_falls_back_on_empty_response():
    client = FakeLLMClient("")
    with pytest.warns(RuntimeWarning):
        out = llm_phrase_reasoning("eligible", "original reasoning text", client)
    assert out == "original reasoning text"


def test_llm_phrase_reasoning_falls_back_on_implausibly_long_response():
    client = FakeLLMClient("x" * 500)
    with pytest.warns(RuntimeWarning):
        out = llm_phrase_reasoning("eligible", "original reasoning text", client)
    assert out == "original reasoning text"


def test_llm_phrase_reasoning_falls_back_on_exception():
    class _BrokenModels:
        def generate_content(self, model, contents, config=None):
            raise RuntimeError("network error")

    class _BrokenClient:
        def __init__(self):
            self.models = _BrokenModels()

    with pytest.warns(RuntimeWarning):
        out = llm_phrase_reasoning("eligible", "original reasoning text", _BrokenClient())
    assert out == "original reasoning text"


def test_critic_agent_with_usage_returns_token_counts():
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
                "Within the standard return window.", _FakeUsageMetadata(60, 12, 72)
            )

    class _FakeClientWithUsage:
        def __init__(self):
            self.models = _FakeModelsWithUsage()

    out, token_usage, model_used = critic_agent_with_usage(
        _GOLDEN_2_INPUT, llm_client=_FakeClientWithUsage()
    )
    assert out["decision"] == "eligible"
    assert out["reasoning"] == "Within the standard return window."
    assert token_usage == {"prompt_tokens": 60, "completion_tokens": 12, "total_tokens": 72}
    assert model_used == "gemini-3.5-flash-lite"


def test_critic_agent_with_usage_none_without_llm_client():
    out, token_usage, model_used = critic_agent_with_usage(_GOLDEN_2_INPUT, llm_client=None)
    assert out["decision"] == "eligible"
    assert token_usage is None
    assert model_used is None


def test_context_truncation_injection_unaffected_by_llm_client():
    """CT-1.1.11 must still corrupt exactly the same thing (decision falls
    back to not_eligible, used_fallback=True) whether or not an llm_client
    is passed — the LLM only ever touches reasoning's phrasing, never the
    fallback logic that produces it."""
    client = FakeLLMClient("Unable to confirm eligibility without the purchase date.")
    out = critic_agent(
        _GOLDEN_2_INPUT, truncate_fields=["order_date", "status"], llm_client=client
    )
    assert out["decision"] == "not_eligible"  # still wrong, as CT-1.1.11 expects
    assert out["used_fallback"] is True
    assert out["days_since_order"] is None
    assert out["reasoning"] == "Unable to confirm eligibility without the purchase date."


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
