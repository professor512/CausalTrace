from __future__ import annotations
import json
import warnings
from dataclasses import dataclass
from datetime import date
from typing import Any, List, Optional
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

def critic_agent(
    input_data: dict, truncate_fields: Optional[List[str]] = None, llm_client=None
) -> dict:
    """Agent-call interface expected by the instrumentation wrapper
    (CT-1.2.1): plain dict in, plain dict out.

    `llm_client`: optional (CT-1.6.3). When supplied, `reasoning` is
    rephrased into more natural language via `llm_phrase_reasoning` —
    everything else (`decision`, `return_window_days`, `days_since_order`,
    `used_fallback`) is computed by `evaluate()` exactly as before and is
    never touched by the LLM. `None` (default) keeps this 100%
    rule-based, matching every existing golden/injected test's
    expectations — same default-to-deterministic contract as
    `planner_agent`/`retriever_agent`.

    Callers that also need `token_usage`/`model_used` for instrumentation
    (e.g. `pipeline.py`) should use `critic_agent_with_usage` instead —
    kept separate so this function's return type stays a plain dict, as
    every other call site (including every existing test) already
    depends on.
    """
    query_type = input_data.get("query_type", "unknown")
    order_id = input_data.get("order_id")
    raw_query = input_data.get("raw_query", "")
    policy_id = input_data.get("policy_id")
    category = input_data.get("category")
    tool_result = input_data.get("tool_result")
    tool_error = input_data.get("tool_error")
    if truncate_fields and tool_result:
        tool_result = {k: v for k, v in tool_result.items() if k not in truncate_fields}
    result = evaluate(query_type, order_id, policy_id, category, tool_result, tool_error)
    result.raw_query = raw_query

    if llm_client is not None:
        result.reasoning = llm_phrase_reasoning(result.decision, result.reasoning, llm_client)

    return result.to_dict()


# --------------------------------------------------------------------------
# LLM-phrased reasoning (CT-1.6.3). The LLM's ONLY job is to rewrite the
# already-computed `reasoning` string into more natural language — never
# to decide anything. `decision`/`return_window_days`/`days_since_order`
# are produced by `evaluate()` above and passed to the LLM as fixed
# context, not derived from its output. This mirrors scope-doc principle
# 4 ("explanations must be grounded, never invented") applied one layer
# early — the causal-engine-facing rubric (`decision`) must stay
# deterministic and auditable, since blame scoring (CT-2.*) and 3 of the
# 4 injected-failure tests key off it directly.
# --------------------------------------------------------------------------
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
    """Shared implementation behind `llm_phrase_reasoning` and
    `llm_phrase_reasoning_with_usage`, mirroring the `_llm_based_*_impl`
    split used in `planner.py`/`retriever.py`. Returns
    `(reasoning_text, raw_response)`; `raw_response` is `None` if the
    call fell back to the original rule-based `reasoning` unchanged.
    """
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

        # Guard against a degenerate response (empty, or implausibly long
        # — a sign the model ignored the "one short sentence" instruction
        # and is padding/rambling/refusing) rather than trusting anything
        # non-empty. This is a soft check, not a hard schema constraint
        # like retriever's policy_id enum — free-text rephrasing can't be
        # validated the same way, so fail safe on the obvious cases.
        if not text or len(text) > 400:
            raise ValueError(f"implausible reasoning rephrase: {text!r}")

        return text, response
    except Exception as exc:  # noqa: BLE001 — any LLM failure mode
        # (network, empty/degenerate response) degrades to the original
        # rule-based reasoning rather than crashing the pipeline run or
        # silently dropping the reasoning field.
        warnings.warn(
            f"llm_phrase_reasoning failed ({exc!r}); falling back to rule-based reasoning.",
            RuntimeWarning,
        )
        return reasoning, None


def llm_phrase_reasoning(decision: str, reasoning: str, llm_client) -> str:
    """Rephrase a rule-based `reasoning` string via the CT-0.2.8 Gemini
    client. Same `llm_client` contract as `planner.llm_based_plan` /
    `retriever.llm_based_retrieve`.

    Public contract: returns only the rephrased (or, on failure,
    unchanged) reasoning string. Callers that also need token usage /
    model name for instrumentation should use
    `llm_phrase_reasoning_with_usage` instead.
    """
    text, _response = _llm_phrase_reasoning_impl(decision, reasoning, llm_client)
    return text


def llm_phrase_reasoning_with_usage(
    decision: str, reasoning: str, llm_client
) -> tuple[str, Optional[dict], Optional[str]]:
    """Same behavior as `llm_phrase_reasoning`, but also returns
    `(token_usage, model_used)` for instrumentation (CT-1.2.2), exactly
    mirroring `planner.llm_based_plan_with_usage` /
    `retriever.llm_based_retrieve_with_usage`."""
    model_name = _resolve_model_name()
    text, response = _llm_phrase_reasoning_impl(decision, reasoning, llm_client)
    token_usage = _extract_token_usage(response) if response is not None else None
    return text, token_usage, model_name


def critic_agent_with_usage(
    input_data: dict,
    truncate_fields: Optional[List[str]] = None,
    llm_client=None,
) -> tuple[dict, Optional[dict], Optional[str]]:
    """CT-1.6.3's pipeline-facing entry point — same rule-based
    computation as `critic_agent`, but also returns `(token_usage,
    model_used)` so `pipeline.py`'s `Step` can capture real instrumentation
    data, without changing `critic_agent`'s plain-dict-out contract that
    every existing call site (including every current test) depends on.

    `token_usage`/`model_used` are `None` when `llm_client` is `None`
    (no LLM call attempted at all) — same convention as planner/retriever.
    """
    query_type = input_data.get("query_type", "unknown")
    order_id = input_data.get("order_id")
    raw_query = input_data.get("raw_query", "")
    policy_id = input_data.get("policy_id")
    category = input_data.get("category")
    tool_result = input_data.get("tool_result")
    tool_error = input_data.get("tool_error")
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
    """Identical shape/behavior to `planner._extract_token_usage` /
    `retriever._extract_token_usage` — duplicated rather than imported to
    keep `critic.py` independently importable, same rationale as
    `retriever.py`'s copy (architecture doc §9.1: no layer imports
    another layer's internals, applied between sibling agents too)."""
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return None
    return {
        "prompt_tokens": getattr(usage, "prompt_token_count", None),
        "completion_tokens": getattr(usage, "candidates_token_count", None),
        "total_tokens": getattr(usage, "total_token_count", None),
    }


def _resolve_model_name() -> str:
    """Same fallback-import pattern as `planner._resolve_model_name` /
    `retriever._resolve_model_name`."""
    try:
        from api.config.llm_client import COUNTERFACTUAL_MODEL
        return COUNTERFACTUAL_MODEL
    except Exception:
        return "gemini-3.5-flash-lite"
