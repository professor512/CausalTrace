"""
Unit tests for CT-1.6.4 — executor.py's optional LLM-backed rephrasing
path (order_status / policy_question only).

Mirrors the FakeLLMClient pattern already used in tests/test_planner.py,
tests/test_retriever.py, and tests/test_critic.py.
"""
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from agents.executor import (
    build_response,
    executor_agent,
    executor_agent_with_usage,
    llm_render_order_status,
    llm_render_order_status_with_usage,
    llm_render_policy_question,
    llm_render_policy_question_with_usage,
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


_ORDER_1042_RESULT = {
    "order_id": "1042",
    "item": "blender",
    "order_date": "2026-08-06",
    "status": "delivered",
}


# --------------------------------------------------------------------------
# order_status — happy path rewrite + guardrail
# --------------------------------------------------------------------------
def test_llm_render_order_status_uses_client_response_when_valid():
    client = FakeLLMClient("Order #1042 (blender) is currently delivered — enjoy!")
    text = llm_render_order_status(_ORDER_1042_RESULT, None, client)
    assert "1042" in text
    assert "delivered" in text.lower()


def test_llm_render_order_status_falls_back_when_facts_dropped():
    # Rewrite drops the status word entirely -> guardrail must reject it.
    client = FakeLLMClient("Thanks for checking in about your blender order!")
    with pytest.warns(RuntimeWarning):
        text = llm_render_order_status(_ORDER_1042_RESULT, None, client)
    assert text == "Your order #1042 (blender) is currently: delivered."


def test_llm_render_order_status_falls_back_on_exception():
    class _BrokenModels:
        def generate_content(self, model, contents, config=None):
            raise RuntimeError("network error")

    class _BrokenClient:
        def __init__(self):
            self.models = _BrokenModels()

    with pytest.warns(RuntimeWarning):
        text = llm_render_order_status(_ORDER_1042_RESULT, None, _BrokenClient())
    assert text == "Your order #1042 (blender) is currently: delivered."


def test_llm_render_order_status_skips_llm_when_no_tool_result():
    # No order found — nothing to rephrase, stay deterministic, no LLM call.
    client = FakeLLMClient("this should never be used")
    text = llm_render_order_status(None, "No such order_id: '9999'", client)
    assert text == "We couldn't find that order. (No such order_id: '9999')"


def test_llm_render_order_status_with_usage_returns_token_counts():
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
                "Order #1042 (blender) is currently delivered.",
                _FakeUsageMetadata(50, 15, 65),
            )

    class _FakeClientWithUsage:
        def __init__(self):
            self.models = _FakeModelsWithUsage()

    text, token_usage, model_used = llm_render_order_status_with_usage(
        _ORDER_1042_RESULT, None, _FakeClientWithUsage()
    )
    assert "1042" in text
    assert token_usage == {"prompt_tokens": 50, "completion_tokens": 15, "total_tokens": 65}
    assert model_used == "gemini-3.5-flash-lite"


# --------------------------------------------------------------------------
# policy_question — happy path rewrite + category-aware guardrail
# --------------------------------------------------------------------------
def test_llm_render_policy_question_uses_client_response_when_valid():
    client = FakeLLMClient(
        "Just so you know, gift cards can't be returned or refunded — they're non-returnable."
    )
    text = llm_render_policy_question(
        "Gift cards are non-returnable and non-refundable under any circumstances.",
        "gift_card",
        client,
    )
    assert "gift card" in text.lower()
    assert "non-returnable" in text.lower()


def test_llm_render_policy_question_falls_back_when_category_keyword_dropped():
    # Drops "non-returnable" entirely -> guardrail must reject it.
    client = FakeLLMClient("Gift cards have some special rules, unfortunately.")
    with pytest.warns(RuntimeWarning):
        text = llm_render_policy_question(
            "Gift cards are non-returnable and non-refundable under any circumstances.",
            "gift_card",
            client,
        )
    assert text == "Gift cards are non-returnable and non-refundable under any circumstances."


def test_llm_render_policy_question_electronics_requires_window_number():
    client = FakeLLMClient("Electronics get a shorter return window than other items.")
    with pytest.warns(RuntimeWarning):
        text = llm_render_policy_question(
            "Electronic items may only be returned within 14 days of purchase.",
            "electronics",
            client,
        )
    assert text == "Electronic items may only be returned within 14 days of purchase."


def test_llm_render_policy_question_skips_llm_when_no_policy_text():
    client = FakeLLMClient("this should never be used")
    text = llm_render_policy_question(None, None, client)
    assert text == "We don't have policy details for that right now — please contact support."


def test_llm_render_policy_question_with_usage_returns_token_counts():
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
                "Gift cards are non-returnable, no exceptions.",
                _FakeUsageMetadata(40, 10, 50),
            )

    class _FakeClientWithUsage:
        def __init__(self):
            self.models = _FakeModelsWithUsage()

    text, token_usage, model_used = llm_render_policy_question_with_usage(
        "Gift cards are non-returnable and non-refundable under any circumstances.",
        "gift_card",
        _FakeClientWithUsage(),
    )
    assert "non-returnable" in text.lower()
    assert token_usage == {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50}
    assert model_used == "gemini-3.5-flash-lite"


# --------------------------------------------------------------------------
# return_eligibility / refund must NEVER touch llm_client
# --------------------------------------------------------------------------
def test_return_eligibility_ignores_llm_client_entirely():
    client = FakeLLMClient("this should never be used")
    text, confirmation = build_response(
        query_type="return_eligibility",
        decision="eligible",
        reasoning="10 day(s) since purchase vs a 30-day window",
        order_id="1042",
        tool_result=_ORDER_1042_RESULT,
        tool_error=None,
        policy_text="Most items may be returned within 30 days of purchase for a full refund.",
        llm_client=client,
    )
    assert text == "Yes, eligible for return"
    assert confirmation is None


def test_refund_ignores_llm_client_entirely():
    client = FakeLLMClient("this should never be used")
    refund_result = {
        "order_id": "1042",
        "refund_amount": 49.99,
        "confirmation_id": "MOCK-REFUND-1042",
        "status": "confirmed",
    }
    text, confirmation = build_response(
        query_type="refund",
        decision="refund_confirmed",
        reasoning="refund_amount 49.99 matches order_total 49.99",
        order_id="1042",
        tool_result=refund_result,
        tool_error=None,
        policy_text=None,
        llm_client=client,
    )
    assert text == "Your refund of $49.99 for order #1042 has been confirmed."
    assert confirmation == refund_result


# --------------------------------------------------------------------------
# executor_agent / executor_agent_with_usage — end-to-end wiring
# --------------------------------------------------------------------------
def test_executor_agent_defaults_to_templated_without_llm_client():
    out = executor_agent(
        {
            "query_type": "order_status",
            "decision": None,
            "reasoning": None,
            "order_id": "1042",
            "raw_query": "Where's my order #1042?",
            "tool_result": _ORDER_1042_RESULT,
            "tool_error": None,
            "policy_text": None,
            "category": None,
        }
    )
    assert out["response_text"] == "Your order #1042 (blender) is currently: delivered."


def test_executor_agent_uses_llm_client_for_order_status():
    client = FakeLLMClient("Order #1042 (blender) is currently delivered.")
    out = executor_agent(
        {
            "query_type": "order_status",
            "decision": None,
            "reasoning": None,
            "order_id": "1042",
            "raw_query": "Where's my order #1042?",
            "tool_result": _ORDER_1042_RESULT,
            "tool_error": None,
            "policy_text": None,
            "category": None,
        },
        llm_client=client,
    )
    assert "1042" in out["response_text"]
    assert "delivered" in out["response_text"].lower()


def test_executor_agent_with_usage_captures_token_usage_for_order_status():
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
                "Order #1042 (blender) is currently delivered.",
                _FakeUsageMetadata(50, 15, 65),
            )

    class _FakeClientWithUsage:
        def __init__(self):
            self.models = _FakeModelsWithUsage()

    out, token_usage, model_used = executor_agent_with_usage(
        {
            "query_type": "order_status",
            "decision": None,
            "reasoning": None,
            "order_id": "1042",
            "raw_query": "Where's my order #1042?",
            "tool_result": _ORDER_1042_RESULT,
            "tool_error": None,
            "policy_text": None,
            "category": None,
        },
        llm_client=_FakeClientWithUsage(),
    )
    assert "1042" in out["response_text"]
    assert token_usage == {"prompt_tokens": 50, "completion_tokens": 15, "total_tokens": 65}
    assert model_used == "gemini-3.5-flash-lite"


def test_executor_agent_with_usage_none_for_return_eligibility_even_with_llm_client():
    """golden-2: decision/response_text must be byte-identical regardless
    of llm_client, and no token usage should be reported since the
    return_eligibility branch never calls the LLM."""
    client = FakeLLMClient("this should never be used")
    out, token_usage, model_used = executor_agent_with_usage(
        {
            "query_type": "return_eligibility",
            "decision": "eligible",
            "reasoning": "10 day(s) since purchase vs a 30-day window",
            "order_id": "1042",
            "raw_query": "Can I return order #1042, a blender bought 10 days ago?",
            "tool_result": _ORDER_1042_RESULT,
            "tool_error": None,
            "policy_text": "Most items may be returned within 30 days of purchase for a full refund.",
            "category": "standard",
        },
        llm_client=client,
    )
    assert out["response_text"] == "Yes, eligible for return"
    assert token_usage is None
    assert model_used is None


def test_executor_agent_with_usage_none_without_llm_client():
    out, token_usage, model_used = executor_agent_with_usage(
        {
            "query_type": "order_status",
            "decision": None,
            "reasoning": None,
            "order_id": "1042",
            "raw_query": "Where's my order #1042?",
            "tool_result": _ORDER_1042_RESULT,
            "tool_error": None,
            "policy_text": None,
            "category": None,
        },
        llm_client=None,
    )
    assert out["response_text"] == "Your order #1042 (blender) is currently: delivered."
    assert token_usage is None
    assert model_used is None


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
