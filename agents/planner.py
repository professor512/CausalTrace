"""
Planner agent — CausalTrace toy pipeline (CT-1.1.1, instrumented per CT-1.2.4)
"""

from __future__ import annotations

import json
import re
import warnings
from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional

from instrumentation.instrument import instrument

AGENT_ROLE = "planner"


class QueryType(str, Enum):
    ORDER_STATUS = "order_status"
    RETURN_ELIGIBILITY = "return_eligibility"
    POLICY_QUESTION = "policy_question"
    REFUND = "refund"
    UNKNOWN = "unknown"


PLANNER_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "query_type": {
            "type": "string",
            "enum": [qt.value for qt in QueryType],
        },
        "needs_order_lookup": {"type": "boolean"},
        "needs_policy_lookup": {"type": "boolean"},
        "order_id": {"type": ["string", "null"]},
        "raw_query": {"type": "string"},
    },
    "required": [
        "query_type",
        "needs_order_lookup",
        "needs_policy_lookup",
        "order_id",
        "raw_query",
    ],
    "additionalProperties": False,
}


@dataclass
class PlannerOutput:
    query_type: QueryType
    needs_order_lookup: bool
    needs_policy_lookup: bool
    order_id: Optional[str]
    raw_query: str

    def to_dict(self) -> dict:
        return {
            "query_type": self.query_type.value,
            "needs_order_lookup": self.needs_order_lookup,
            "needs_policy_lookup": self.needs_policy_lookup,
            "order_id": self.order_id,
            "raw_query": self.raw_query,
        }


_ORDER_ID_RE = re.compile(r"#\s?(\d{3,})")

_REFUND_KEYWORDS = ("refund", "issue a refund", "give me my money back")
_RETURN_KEYWORDS = ("return", "send back", "eligible", "eligibility")
_POLICY_ONLY_KEYWORDS = ("policy", "policies", "rules", "what's your", "what is your")
_ORDER_STATUS_KEYWORDS = ("where's my order", "where is my order", "status", "track")


def _extract_order_id(query: str) -> Optional[str]:
    match = _ORDER_ID_RE.search(query)
    return match.group(1) if match else None


def _classify(query: str, has_order_id: bool) -> QueryType:
    q = query.lower()

    if any(k in q for k in _REFUND_KEYWORDS):
        return QueryType.REFUND

    if any(k in q for k in _RETURN_KEYWORDS) and has_order_id:
        return QueryType.RETURN_ELIGIBILITY

    if any(k in q for k in _POLICY_ONLY_KEYWORDS) and not has_order_id:
        return QueryType.POLICY_QUESTION

    if any(k in q for k in _ORDER_STATUS_KEYWORDS) and has_order_id:
        return QueryType.ORDER_STATUS

    if has_order_id:
        return QueryType.ORDER_STATUS
    return QueryType.UNKNOWN


def _lookup_flags(query_type: QueryType, has_order_id: bool) -> tuple[bool, bool]:
    """(needs_order_lookup, needs_policy_lookup) for a query type."""
    if query_type == QueryType.ORDER_STATUS:
        return True, False
    if query_type == QueryType.RETURN_ELIGIBILITY:
        return True, True
    if query_type == QueryType.POLICY_QUESTION:
        return False, True
    if query_type == QueryType.REFUND:
        return True, False
    return has_order_id, True


def rule_based_plan(query: str) -> PlannerOutput:
    order_id = _extract_order_id(query)
    has_order_id = order_id is not None
    query_type = _classify(query, has_order_id)
    needs_order_lookup, needs_policy_lookup = _lookup_flags(query_type, has_order_id)

    return PlannerOutput(
        query_type=query_type,
        needs_order_lookup=needs_order_lookup,
        needs_policy_lookup=needs_policy_lookup,
        order_id=order_id,
        raw_query=query,
    )


_PLANNER_PROMPT_TEMPLATE = """You are the planner agent in an e-commerce \
customer-support pipeline. Read the customer's query and classify it.

query_type must be exactly one of:
- "order_status": asking where an order is / its current status
- "return_eligibility": asking whether a specific order can be returned
- "policy_question": asking about return/refund policy in general, no \
specific order referenced
- "refund": asking for a refund to be issued on a specific order
- "unknown": doesn't clearly fit any of the above

needs_order_lookup: true if answering requires looking up a specific order \
(status, date, item) via the order-lookup tool.
needs_policy_lookup: true if answering requires checking the return/refund \
policy text.
order_id: the order number referenced in the query, digits only, no "#". \
null if no order is referenced.

Respond with ONLY a JSON object with keys: query_type, needs_order_lookup, \
needs_policy_lookup, order_id. No other text.

Customer query: "{query}"
"""


def _extract_token_usage(response) -> Optional[dict]:
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return None
    return {
        "prompt_tokens": getattr(usage, "prompt_token_count", None),
        "completion_tokens": getattr(usage, "candidates_token_count", None),
        "total_tokens": getattr(usage, "total_token_count", None),
    }


def _llm_based_plan_impl(
    query: str, llm_client
) -> tuple[PlannerOutput, Optional[Any]]:
    try:
        model_name = _resolve_model_name()
        prompt = _PLANNER_PROMPT_TEMPLATE.format(query=query)
        response = llm_client.models.generate_content(
            model=model_name,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        parsed = json.loads(response.text)

        query_type_raw = parsed["query_type"]
        needs_order_lookup = bool(parsed["needs_order_lookup"])
        needs_policy_lookup = bool(parsed["needs_policy_lookup"])
        order_id = parsed.get("order_id") or None

        try:
            query_type = QueryType(query_type_raw)
        except ValueError:
            query_type = QueryType.UNKNOWN

        result = PlannerOutput(
            query_type=query_type,
            needs_order_lookup=needs_order_lookup,
            needs_policy_lookup=needs_policy_lookup,
            order_id=str(order_id) if order_id is not None else None,
            raw_query=query,
        )
        return result, response
    except Exception as exc:  # noqa: BLE001
        warnings.warn(
            f"llm_based_plan failed ({exc!r}); falling back to rule_based_plan.",
            RuntimeWarning,
        )
        return rule_based_plan(query), None


def llm_based_plan(query: str, llm_client) -> PlannerOutput:
    result, _response = _llm_based_plan_impl(query, llm_client)
    return result


def llm_based_plan_with_usage(
    query: str, llm_client
) -> tuple[PlannerOutput, Optional[dict], Optional[str]]:
    model_name = _resolve_model_name()
    result, response = _llm_based_plan_impl(query, llm_client)
    token_usage = _extract_token_usage(response) if response is not None else None
    return result, token_usage, model_name


def _resolve_model_name() -> str:
    try:
        from api.config.llm_client import COUNTERFACTUAL_MODEL

        return COUNTERFACTUAL_MODEL
    except Exception:
        return "gemini-3.5-flash-lite"


def plan(query: str, llm_client=None) -> PlannerOutput:
    if llm_client is not None:
        return llm_based_plan(query, llm_client)
    return rule_based_plan(query)


# --------------------------------------------------------------------------
# CT-1.2.4 — instrumented at the definition site. `planner_agent` is the
# plain dict-in/dict-out interface every call site (tests, pipeline.py,
# scripts/test_planner_live.py) already uses, so decorating it here is a
# non-invasive, mechanical pass: outside an `active_trace(...)` block this
# is a pure passthrough (every existing test keeps passing unmodified),
# and inside one it self-records a Node with `expected_output_schema` set
# to PLANNER_OUTPUT_SCHEMA. Real per-call `token_usage`/`model_used` for
# the LLM-backed path are NOT visible from this function's plain-dict
# output (that data lives on the raw google-genai response, discarded by
# `plan()`), so pipeline.py's orchestrator captures those itself via
# `instrumented_call` around `llm_based_plan_with_usage` directly, and
# calls this decorated `planner_agent` only for the deterministic path —
# see agents/pipeline.py's `run_pipeline`.
# --------------------------------------------------------------------------
def force_query_type(result: PlannerOutput, query_type: str) -> PlannerOutput:
    """CT-3.1.2 fault hook: the planner misroutes the query. The forced type
    is applied consistently (lookup flags follow it), as a real misrouting
    planner would; the extracted order_id is kept."""
    qt = QueryType(query_type)
    needs_order_lookup, needs_policy_lookup = _lookup_flags(qt, result.order_id is not None)
    return PlannerOutput(
        query_type=qt,
        needs_order_lookup=needs_order_lookup,
        needs_policy_lookup=needs_policy_lookup,
        order_id=result.order_id,
        raw_query=result.raw_query,
    )


@instrument(AGENT_ROLE, PLANNER_OUTPUT_SCHEMA)
def planner_agent(input_data: dict, llm_client=None) -> dict:
    query = input_data["query"]
    forced = input_data.get("force_query_type")  # CT-3.1.2 injection hook
    if forced is not None:  # like force_policy_id: always the deterministic path
        return force_query_type(rule_based_plan(query), forced).to_dict()
    result = plan(query, llm_client=llm_client)
    return result.to_dict()


if __name__ == "__main__":
    import json

    sample_queries = [
        "Where's my order #1042?",
        "Can I return order #1042, a blender bought 10 days ago?",
        "Can I return order #1055, headphones bought 20 days ago?",
        "What's your return policy on gift cards?",
        "Refund order #1042, I already confirmed eligibility.",
    ]
    for q in sample_queries:
        out = planner_agent({"query": q})
        print(json.dumps({"query": q, "output": out}, indent=2))
