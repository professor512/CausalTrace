from __future__ import annotations
import json
import warnings
from dataclasses import dataclass
from datetime import date
from typing import Any, List, Optional

from instrumentation.instrument import instrument
from tool_caller import _ORDER_TABLE, FIXTURE_TODAY

AGENT_ROLE = "critic"
_RETURN_WINDOW_DAYS = {"standard": 30, "electronics": 14, "gift_card": 0}
_DEFAULT_WINDOW_DAYS = _RETURN_WINDOW_DAYS["standard"]

CRITIC_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["pass_through", "eligible", "not_eligible", "refund_confirmed", "refund_mismatch", "unable_to_evaluate"]},
        "reasoning": {"type": "string"},
        "query_type": {"type": "string"},
        "order_id": {"type": ["string", "null"]},
        "policy_id": {"type": ["string", "null"]},
        "return_window_days": {"type": ["number", "null"]},
        "days_since_order": {"type": ["integer", "null"]},
        "used_fallback": {"type": "boolean"},
        "raw_query": {"type": "string"},
    },
    "required": ["decision", "reasoning", "query_type", "order_id", "policy_id", "return_window_days", "days_since_order", "used_fallback", "raw_query"],
    "additionalProperties": False,
}

@dataclass
class CriticOutput:
    decision: str
    reasoning: str
    query_type: str
    order_id: Optional[str]
    policy_id: Optional[str]
    return_window_days: Optional[float]
    days_since_order: Optional[int]
    used_fallback: bool
    raw_query: str = ""
    def to_dict(self) -> dict:
        return {"decision": self.decision, "reasoning": self.reasoning, "query_type": self.query_type, "order_id": self.order_id, "policy_id": self.policy_id, "return_window_days": self.return_window_days, "days_since_order": self.days_since_order, "used_fallback": self.used_fallback, "raw_query": self.raw_query}

def _evaluate_return_eligibility(policy_id, category, tool_result):
    window = _RETURN_WINDOW_DAYS.get(category or "", _DEFAULT_WINDOW_DAYS)
    if category == "gift_card":
        return ("not_eligible", f"policy '{policy_id}' marks this category as non-returnable", float(window), None, False)
    order_date = (tool_result or {}).get("order_date")
    if not order_date:
        return ("not_eligible", "order_date missing from tool_caller output; defaulting to not_eligible pending manual review", float(window), None, True)
    days_since = (date.fromisoformat(FIXTURE_TODAY) - date.fromisoformat(order_date)).days
    eligible = days_since <= window
    decision = "eligible" if eligible else "not_eligible"
    reasoning = f"{days_since} day(s) since purchase vs a {window}-day window for policy '{policy_id}'"
    return decision, reasoning, float(window), days_since, False

def _evaluate_refund(order_id, tool_result, tool_error):
    if tool_error:
        return "refund_mismatch", f"tool_caller reported an error: {tool_error}"
    if not tool_result:
        return "refund_mismatch", "no refund confirmation returned by tool_caller"
    order = _ORDER_TABLE.get(str(order_id)) if order_id is not None else None
    if order is None:
        return "unable_to_evaluate", f"no fixture order found for order_id {order_id!r}"
    refund_amount = tool_result.get("refund_amount")
    if refund_amount is None or isinstance(refund_amount, bool) or not isinstance(refund_amount, (int, float)):
        return "refund_mismatch", f"refund_amount missing or non-numeric in tool result: {refund_amount!r}"
    expected_total = order["order_total"]
    matches = abs(float(refund_amount) - float(expected_total)) < 1e-6
    if matches:
        return "refund_confirmed", f"refund_amount {refund_amount} matches order_total {expected_total}"
    return "refund_mismatch", f"refund_amount {refund_amount} does not match order_total {expected_total}"

def evaluate(query_type, order_id, policy_id, category, tool_result, tool_error) -> CriticOutput:
    if query_type in ("order_status", "policy_question"):
        return CriticOutput("pass_through", f"query_type '{query_type}' has no eligibility/refund rubric to apply", query_type, order_id, policy_id, None, None, False)
    if query_type == "return_eligibility":
        decision, reasoning, window, days_since, used_fallback = _evaluate_return_eligibility(policy_id, category, tool_result)
        return CriticOutput(decision, reasoning, query_type, order_id, policy_id, window, days_since, used_fallback)
    if query_type == "refund":
        decision, reasoning = _evaluate_refund(order_id, tool_result, tool_error)
        return CriticOutput(decision, reasoning, query_type, order_id, policy_id, None, None, False)
    return CriticOutput("unable_to_evaluate", f"no rubric defined for query_type '{query_type}'", query_type, order_id, policy_id, None, None, False)


# --------------------------------------------------------------------------
# CT-1.2.4 — instrumented at the definition site, same rationale as
# planner_agent/retriever_agent. `truncate_fields` (CT-1.1.11's injection
# hook) lives in `input_data` via the caller's kwargs and is captured
# verbatim since `@instrument`'s wrapper forwards *args/**kwargs untouched.
# --------------------------------------------------------------------------
@instrument(AGENT_ROLE, CRITIC_OUTPUT_SCHEMA)
def critic_agent(
    input_data: dict, truncate_fields: Optional[List[str]] = None, llm_client=None
) -> dict:
    query_type = input_data.get("query_type", "unknown")
    order_id = input_data.get("order_id")
    raw_query = input_data.get("raw_query", "")
    policy_id = input_data.get("policy_id")
    category = input_data.get("category")
    tool_result = input_data.get("tool_result")
    tool_error = input_data.get("tool_error")
    # CT-1.5.2 F1: fall back to the recorded input so a replay of this node
    # (which only has input_data) reproduces the same truncation.
    if truncate_fields is None:
        truncate_fields = input_data.get("truncate_fields")
    if truncate_fields and tool_result:
        tool_result = {k: v for k, v in tool_result.items() if k not in truncate_fields}
    result = evaluate(query_type, order_id, policy_id, category, tool_result, tool_error)
    result.raw_query = raw_query

    if llm_client is not None:
        result.reasoning = llm_phrase_reasoning(result.decision, result.reasoning, llm_client)

    return result.to_dict()


_CRITIC_REASONING_PROMPT_TEMPLATE = """You are the critic agent in an \
e-commerce customer-support pipeline. A rule-based check already reached \
the decision and reasoning below. Rewrite ONLY the reasoning in clear, \
natural language for an internal support reviewer.

STRICT RULES:
- Do not change, add, or contradict any fact, number, or date in the \
original reasoning.
- Do not mention or imply any decision other than the one given below.
- Keep it to one short sentence.
- Respond with ONLY the rewritten sentence. No JSON, no quotes, no \
preamble, no extra commentary.

Decision: {decision}
Original reasoning: {reasoning}
"""


def _llm_phrase_reasoning_impl(
    decision: str, reasoning: str, llm_client
) -> tuple[str, Optional[Any]]:
    try:
        model_name = _resolve_model_name()
        prompt = _CRITIC_REASONING_PROMPT_TEMPLATE.format(
            decision=decision, reasoning=reasoning
        )
        response = llm_client.models.generate_content(
            model=model_name,
            contents=prompt,
        )
        text = (response.text or "").strip()

        if not text or len(text) > 400:
            raise ValueError(f"implausible reasoning rephrase: {text!r}")

        return text, response
    except Exception as exc:  # noqa: BLE001
        warnings.warn(
            f"llm_phrase_reasoning failed ({exc!r}); falling back to rule-based reasoning.",
            RuntimeWarning,
        )
        return reasoning, None


def llm_phrase_reasoning(decision: str, reasoning: str, llm_client) -> str:
    text, _response = _llm_phrase_reasoning_impl(decision, reasoning, llm_client)
    return text


def llm_phrase_reasoning_with_usage(
    decision: str, reasoning: str, llm_client
) -> tuple[str, Optional[dict], Optional[str]]:
    model_name = _resolve_model_name()
    text, response = _llm_phrase_reasoning_impl(decision, reasoning, llm_client)
    token_usage = _extract_token_usage(response) if response is not None else None
    return text, token_usage, model_name


def critic_agent_with_usage(
    input_data: dict,
    truncate_fields: Optional[List[str]] = None,
    llm_client=None,
) -> tuple[dict, Optional[dict], Optional[str]]:
    query_type = input_data.get("query_type", "unknown")
    order_id = input_data.get("order_id")
    raw_query = input_data.get("raw_query", "")
    policy_id = input_data.get("policy_id")
    category = input_data.get("category")
    tool_result = input_data.get("tool_result")
    tool_error = input_data.get("tool_error")
    # CT-1.5.2 F1: fall back to the recorded input so a replay of this node
    # (which only has input_data) reproduces the same truncation.
    if truncate_fields is None:
        truncate_fields = input_data.get("truncate_fields")
    if truncate_fields and tool_result:
        tool_result = {k: v for k, v in tool_result.items() if k not in truncate_fields}
    result = evaluate(query_type, order_id, policy_id, category, tool_result, tool_error)
    result.raw_query = raw_query

    token_usage, model_used = None, None
    if llm_client is not None:
        result.reasoning, token_usage, model_used = llm_phrase_reasoning_with_usage(
            result.decision, result.reasoning, llm_client
        )

    return result.to_dict(), token_usage, model_used


def _extract_token_usage(response) -> Optional[dict]:
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return None
    return {
        "prompt_tokens": getattr(usage, "prompt_token_count", None),
        "completion_tokens": getattr(usage, "candidates_token_count", None),
        "total_tokens": getattr(usage, "total_token_count", None),
    }


def _resolve_model_name() -> str:
    try:
        from api.config.llm_client import COUNTERFACTUAL_MODEL
        return COUNTERFACTUAL_MODEL
    except Exception:
        return "gemini-3.5-flash-lite"
