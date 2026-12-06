"""
Executor agent — CausalTrace toy pipeline (CT-1.1.5, instrumented per CT-1.2.4)
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Any, Optional

from instrumentation.instrument import instrument

AGENT_ROLE = "executor"

_ELIGIBLE_TEXT = "Yes, eligible for return"
_NOT_ELIGIBLE_TEXT = "No, outside the return window"

EXECUTOR_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "response_text": {"type": "string"},
        "confirmation": {
            "type": ["object", "null"],
            "properties": {
                "order_id": {"type": "string"},
                "refund_amount": {"type": "number"},
                "confirmation_id": {"type": "string"},
                "status": {"type": "string"},
            },
            "required": ["order_id", "refund_amount", "confirmation_id", "status"],
            "additionalProperties": False,
        },
        "query_type": {"type": "string"},
        "decision": {"type": ["string", "null"]},
        "order_id": {"type": ["string", "null"]},
        "raw_query": {"type": "string"},
    },
    "required": [
        "response_text",
        "confirmation",
        "query_type",
        "decision",
        "order_id",
        "raw_query",
    ],
    "additionalProperties": False,
}


@dataclass
class ExecutorOutput:
    response_text: str
    confirmation: Optional[dict]
    query_type: str
    decision: Optional[str]
    order_id: Optional[str]
    raw_query: str = ""

    def to_dict(self) -> dict:
        return {
            "response_text": self.response_text,
            "confirmation": self.confirmation,
            "query_type": self.query_type,
            "decision": self.decision,
            "order_id": self.order_id,
            "raw_query": self.raw_query,
        }


def _render_order_status(tool_result: Optional[dict], tool_error: Optional[str]) -> str:
    if tool_result:
        return (
            f"Your order #{tool_result['order_id']} ({tool_result['item']}) "
            f"is currently: {tool_result['status']}."
        )
    return (
        "We couldn't find that order."
        + (f" ({tool_error})" if tool_error else "")
    )


def _render_policy_question(policy_text: Optional[str]) -> str:
    if policy_text:
        return policy_text
    return "We don't have policy details for that right now — please contact support."


def _render_return_eligibility(decision: str, reasoning: str) -> str:
    if decision == "eligible":
        return _ELIGIBLE_TEXT
    if decision == "not_eligible":
        return _NOT_ELIGIBLE_TEXT
    return f"We're unable to determine return eligibility right now: {reasoning}"


def _render_refund(
    decision: str,
    reasoning: str,
    tool_result: Optional[dict],
) -> tuple[str, Optional[dict]]:
    if decision == "refund_confirmed" and tool_result:
        confirmation = {
            "order_id": tool_result["order_id"],
            "refund_amount": tool_result["refund_amount"],
            "confirmation_id": tool_result["confirmation_id"],
            "status": tool_result["status"],
        }
        return (
            f"Your refund of ${tool_result['refund_amount']:.2f} for order "
            f"#{tool_result['order_id']} has been confirmed.",
            confirmation,
        )
    return (
        f"We were unable to process that refund: {reasoning}",
        None,
    )


_ORDER_STATUS_PROMPT_TEMPLATE = """You are the executor agent in an \
e-commerce customer-support pipeline. A tool call already looked up the \
order and found the facts below. Rewrite this into a short, natural \
customer-facing message.

STRICT RULES:
- Do not change, add, or invent any fact — the order id, item, and status \
must stay exactly as given.
- The order id and the status word must both appear, verbatim, somewhere \
in your reply.
- Keep it to one or two short sentences.
- Respond with ONLY the message. No JSON, no quotes, no preamble.

Order ID: {order_id}
Item: {item}
Status: {status}
"""

_POLICY_QUESTION_PROMPT_TEMPLATE = """You are the executor agent in an \
e-commerce customer-support pipeline. A policy lookup already found the \
policy text below. Rewrite it into a short, natural customer-facing \
message.

STRICT RULES:
- Do not change, add, or contradict any fact in the policy text (windows, \
categories, exceptions).
- Keep it to one or two short sentences.
- Respond with ONLY the message. No JSON, no quotes, no preamble.

Policy text: {policy_text}
"""

_POLICY_REQUIRED_KEYWORDS: dict[str, tuple[str, ...]] = {
    "gift_card": ("gift card", "non-returnable"),
    "electronics": ("14",),
    "standard": ("30",),
}

_MAX_REWRITE_LENGTH = 400


def _validate_order_status_text(text: str, tool_result: dict) -> bool:
    if not text or len(text) > _MAX_REWRITE_LENGTH:
        return False
    order_id = str(tool_result.get("order_id", ""))
    status = str(tool_result.get("status", ""))
    if not order_id or not status:
        return False
    return order_id in text and status.lower() in text.lower()


def _validate_policy_question_text(text: str, category: Optional[str]) -> bool:
    if not text or len(text) > _MAX_REWRITE_LENGTH:
        return False
    required = _POLICY_REQUIRED_KEYWORDS.get(category or "", ())
    lowered = text.lower()
    return all(kw.lower() in lowered for kw in required)


def _llm_render_order_status_impl(
    tool_result: Optional[dict], tool_error: Optional[str], llm_client
) -> tuple[str, Optional[Any]]:
    if not tool_result:
        return _render_order_status(tool_result, tool_error), None

    try:
        model_name = _resolve_model_name()
        prompt = _ORDER_STATUS_PROMPT_TEMPLATE.format(
            order_id=tool_result["order_id"],
            item=tool_result["item"],
            status=tool_result["status"],
        )
        response = llm_client.models.generate_content(
            model=model_name,
            contents=prompt,
        )
        text = (response.text or "").strip()

        if not _validate_order_status_text(text, tool_result):
            raise ValueError(f"rewritten order-status text failed validation: {text!r}")

        return text, response
    except Exception as exc:  # noqa: BLE001
        warnings.warn(
            f"llm_render_order_status failed ({exc!r}); falling back to templated response.",
            RuntimeWarning,
        )
        return _render_order_status(tool_result, tool_error), None


def llm_render_order_status(
    tool_result: Optional[dict], tool_error: Optional[str], llm_client
) -> str:
    text, _response = _llm_render_order_status_impl(tool_result, tool_error, llm_client)
    return text


def llm_render_order_status_with_usage(
    tool_result: Optional[dict], tool_error: Optional[str], llm_client
) -> tuple[str, Optional[dict], Optional[str]]:
    model_name = _resolve_model_name()
    text, response = _llm_render_order_status_impl(tool_result, tool_error, llm_client)
    token_usage = _extract_token_usage(response) if response is not None else None
    return text, token_usage, model_name


def _llm_render_policy_question_impl(
    policy_text: Optional[str], category: Optional[str], llm_client
) -> tuple[str, Optional[Any]]:
    if not policy_text:
        return _render_policy_question(policy_text), None

    try:
        model_name = _resolve_model_name()
        prompt = _POLICY_QUESTION_PROMPT_TEMPLATE.format(policy_text=policy_text)
        response = llm_client.models.generate_content(
            model=model_name,
            contents=prompt,
        )
        text = (response.text or "").strip()

        if not _validate_policy_question_text(text, category):
            raise ValueError(f"rewritten policy-question text failed validation: {text!r}")

        return text, response
    except Exception as exc:  # noqa: BLE001
        warnings.warn(
            f"llm_render_policy_question failed ({exc!r}); falling back to templated response.",
            RuntimeWarning,
        )
        return _render_policy_question(policy_text), None


def llm_render_policy_question(
    policy_text: Optional[str], category: Optional[str], llm_client
) -> str:
    text, _response = _llm_render_policy_question_impl(policy_text, category, llm_client)
    return text


def llm_render_policy_question_with_usage(
    policy_text: Optional[str], category: Optional[str], llm_client
) -> tuple[str, Optional[dict], Optional[str]]:
    model_name = _resolve_model_name()
    text, response = _llm_render_policy_question_impl(policy_text, category, llm_client)
    token_usage = _extract_token_usage(response) if response is not None else None
    return text, token_usage, model_name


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


def apply_executor_hooks(input_data: dict) -> dict:
    """CT-3.1.2 fault hooks, applied to the executor's *view* of its input
    (the recorded input keeps everything, like the critic's truncate_fields):

      drop_context_fields  these input keys never reach the executor
                           (context truncation at the executor)
      force_decision       render this decision instead of the critic's
                           (an `other` failure: decision-handling bug)
    """
    view = dict(input_data)
    for key in input_data.get("drop_context_fields") or ():
        view[key] = None
    if input_data.get("force_decision") is not None:
        view["decision"] = input_data["force_decision"]
    return view


def build_response(
    query_type: str,
    decision: Optional[str],
    reasoning: Optional[str],
    order_id: Optional[str],
    tool_result: Optional[dict],
    tool_error: Optional[str],
    policy_text: Optional[str],
    llm_client=None,
    category: Optional[str] = None,
) -> tuple[str, Optional[dict]]:
    if query_type == "order_status":
        if llm_client is not None:
            text = llm_render_order_status(tool_result, tool_error, llm_client)
        else:
            text = _render_order_status(tool_result, tool_error)
        return text, None

    if query_type == "policy_question":
        if llm_client is not None:
            text = llm_render_policy_question(policy_text, category, llm_client)
        else:
            text = _render_policy_question(policy_text)
        return text, None

    if query_type == "return_eligibility":
        return _render_return_eligibility(decision or "unable_to_evaluate", reasoning or ""), None

    if query_type == "refund":
        return _render_refund(decision or "unable_to_evaluate", reasoning or "", tool_result)

    return (
        "Sorry, we weren't able to help with that request — a support "
        "agent will follow up.",
        None,
    )


# --------------------------------------------------------------------------
# CT-1.2.4 — instrumented at the definition site, same rationale as the
# other four agents. Because the executor is always the last node in
# v1's fixed pipeline, this node also carries `Run.final_output`
# verbatim (CausalTrace_Data_Model.md §4) — no separate capture needed.
# --------------------------------------------------------------------------
@instrument(AGENT_ROLE, EXECUTOR_OUTPUT_SCHEMA)
def executor_agent(input_data: dict, llm_client=None) -> dict:
    input_data = apply_executor_hooks(input_data)
    query_type = input_data.get("query_type", "unknown")
    decision = input_data.get("decision")
    reasoning = input_data.get("reasoning")
    order_id = input_data.get("order_id")
    raw_query = input_data.get("raw_query", "")
    tool_result = input_data.get("tool_result")
    tool_error = input_data.get("tool_error")
    policy_text = input_data.get("policy_text")
    category = input_data.get("category")

    response_text, confirmation = build_response(
        query_type=query_type,
        decision=decision,
        reasoning=reasoning,
        order_id=order_id,
        tool_result=tool_result,
        tool_error=tool_error,
        policy_text=policy_text,
        llm_client=llm_client,
        category=category,
    )

    result = ExecutorOutput(
        response_text=response_text,
        confirmation=confirmation,
        query_type=query_type,
        decision=decision,
        order_id=order_id,
        raw_query=raw_query,
    )
    return result.to_dict()


def executor_agent_with_usage(
    input_data: dict, llm_client=None
) -> tuple[dict, Optional[dict], Optional[str]]:
    input_data = apply_executor_hooks(input_data)
    query_type = input_data.get("query_type", "unknown")
    decision = input_data.get("decision")
    reasoning = input_data.get("reasoning")
    order_id = input_data.get("order_id")
    raw_query = input_data.get("raw_query", "")
    tool_result = input_data.get("tool_result")
    tool_error = input_data.get("tool_error")
    policy_text = input_data.get("policy_text")
    category = input_data.get("category")

    token_usage: Optional[dict] = None
    model_used: Optional[str] = None

    if llm_client is not None and query_type == "order_status":
        response_text, token_usage, model_used = llm_render_order_status_with_usage(
            tool_result, tool_error, llm_client
        )
        confirmation = None
    elif llm_client is not None and query_type == "policy_question":
        response_text, token_usage, model_used = llm_render_policy_question_with_usage(
            policy_text, category, llm_client
        )
        confirmation = None
    else:
        response_text, confirmation = build_response(
            query_type=query_type,
            decision=decision,
            reasoning=reasoning,
            order_id=order_id,
            tool_result=tool_result,
            tool_error=tool_error,
            policy_text=policy_text,
        )

    result = ExecutorOutput(
        response_text=response_text,
        confirmation=confirmation,
        query_type=query_type,
        decision=decision,
        order_id=order_id,
        raw_query=raw_query,
    )
    return result.to_dict(), token_usage, model_used
