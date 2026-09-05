"""
Planner agent — CausalTrace toy pipeline (CT-1.1.1)

Role (per CausalTrace_Toy_Pipeline_Test_Cases.md §1):
    Decides whether an incoming customer-support query needs an order-status
    lookup (tool_caller), a refund/return-policy lookup (retriever), or both,
    and classifies the query type so downstream agents know what to do.

This is a "stub" implementation in the sense described by CT-1.1.1: it is
fully deterministic (rule/regex based) so the toy pipeline is runnable and
testable end-to-end without an LLM provider decision or API key. A pluggable
LLM hook is included as the extension point for CT-0.2.8's eventual provider
choice — swap `rule_based_plan` for an LLM-backed implementation later
without changing the agent's public interface.

Design notes tying this to other project docs:
    - Output shape matches PLANNER_OUTPUT_SCHEMA, which is what will be
      captured as this node's `expected_output_schema` in the data model
      (CausalTrace_Data_Model.md §5) once instrumentation (CT-1.2.*) wraps
      this function.
    - The `agent_role` constant matches the fixed taxonomy in
      CausalTrace_Data_Model.md §5 (`planner`).
    - query_type values line up with the golden test cases in
      CausalTrace_Toy_Pipeline_Test_Cases.md §2 so CT-1.1.7's golden test
      harness can assert against them directly.
"""

from __future__ import annotations

import json
import re
import warnings
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


AGENT_ROLE = "planner"


class QueryType(str, Enum):
    ORDER_STATUS = "order_status"
    RETURN_ELIGIBILITY = "return_eligibility"
    POLICY_QUESTION = "policy_question"
    REFUND = "refund"
    UNKNOWN = "unknown"


# JSON Schema for this agent's output. Instrumentation (CT-1.2.2) will store
# this as Node.expected_output_schema so the causal engine (CT-2.1.2) can
# later generate a schema-constrained "corrected" substitute for this node.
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

    # Fallbacks: an order id with no other signal is treated as a status
    # check; no order id and no policy keyword is genuinely unclassifiable
    # for this v1 rule set and gets tagged UNKNOWN rather than guessed at.
    if has_order_id:
        return QueryType.ORDER_STATUS
    return QueryType.UNKNOWN


def rule_based_plan(query: str) -> PlannerOutput:
    """Deterministic rule/regex-based planning. Default implementation for v1.

    Matches the routing implied by the golden test cases:
      - golden-1 (order status)        -> order lookup only
      - golden-2 / golden-3 (returns)  -> order lookup + policy lookup
      - golden-4 (policy question)     -> policy lookup only
      - golden-5 (refund)              -> order lookup only (no retriever hop,
                                           per the architecture doc's Layer-1
                                           flow: planner -> tool_caller for
                                           the refund case)
    """
    order_id = _extract_order_id(query)
    has_order_id = order_id is not None
    query_type = _classify(query, has_order_id)

    if query_type == QueryType.ORDER_STATUS:
        needs_order_lookup, needs_policy_lookup = True, False
    elif query_type == QueryType.RETURN_ELIGIBILITY:
        needs_order_lookup, needs_policy_lookup = True, True
    elif query_type == QueryType.POLICY_QUESTION:
        needs_order_lookup, needs_policy_lookup = False, True
    elif query_type == QueryType.REFUND:
        needs_order_lookup, needs_policy_lookup = True, False
    else:  # UNKNOWN — be conservative, check policy so the pipeline can at
        # least respond with something grounded rather than nothing.
        needs_order_lookup, needs_policy_lookup = has_order_id, True

    return PlannerOutput(
        query_type=query_type,
        needs_order_lookup=needs_order_lookup,
        needs_policy_lookup=needs_policy_lookup,
        order_id=order_id,
        raw_query=query,
    )


# Prompt for the LLM-backed planner. Deliberately does NOT ask the model to
# echo back the raw query — we already have it in code, so asking for it
# back would just be one more thing that could come back malformed.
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
    """Pull token counts off a google-genai response's `usage_metadata`,
    into the `{prompt_tokens, completion_tokens, total_tokens}` shape
    `Node.token_usage` expects (CausalTrace_Data_Model.md §5).

    Tolerates responses that don't have `usage_metadata` at all — e.g. the
    `FakeLLMClient` in `tests/test_planner.py` returns a bare object with
    just `.text` — by returning None rather than raising, so instrumenting
    a fake-backed call in a test never breaks on this.
    """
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
    """Shared implementation behind `llm_based_plan` and
    `llm_based_plan_with_usage`. Returns `(PlannerOutput, raw_response)` —
    `raw_response` is the google-genai response object (has
    `.usage_metadata`) on success, or `None` if the call fell back to
    `rule_based_plan`. Kept private: callers that don't need the raw
    response should use `llm_based_plan`, not this.
    """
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
    except Exception as exc:  # noqa: BLE001 — deliberately broad: any LLM
        # failure mode (network, parsing, missing keys) should degrade to
        # the rule-based planner, not crash the pipeline run.
        warnings.warn(
            f"llm_based_plan failed ({exc!r}); falling back to rule_based_plan.",
            RuntimeWarning,
        )
        return rule_based_plan(query), None


def llm_based_plan(query: str, llm_client) -> PlannerOutput:
    """LLM-backed planning via the CT-0.2.8 Gemini client.

    `llm_client` is a `google.genai.Client` instance (see
    `api/config/llm_client.py`), or any object exposing the same
    `.models.generate_content(model=..., contents=..., config=...)`
    interface — the same shape is used by the fake client in
    `tests/test_planner.py`, so this function never needs network access to
    be unit-tested.

    Uses the `COUNTERFACTUAL_MODEL` tier: the planner is a single cheap
    classification call on every request (high volume, low complexity),
    which matches that tier's intended use better than the heavier
    `EXPLANATION_MODEL` tier. Flag for team review if that assumption
    should change.

    On any failure (network error, malformed/non-JSON response, unexpected
    schema) this falls back to `rule_based_plan` rather than raising, so a
    flaky LLM call never takes down the whole pipeline run.

    Public contract unchanged from before: returns only a `PlannerOutput`.
    Callers that also need token usage / model name for instrumentation
    (Node.token_usage / Node.model_used, CausalTrace_Data_Model.md §5)
    should use `llm_based_plan_with_usage` instead.
    """
    result, _response = _llm_based_plan_impl(query, llm_client)
    return result


def llm_based_plan_with_usage(
    query: str, llm_client
) -> tuple[PlannerOutput, Optional[dict], Optional[str]]:
    """Same behavior as `llm_based_plan`, but also returns
    `(token_usage, model_used)` so an instrumentation wrapper (CT-1.2.2)
    can populate real `Node.token_usage` / `Node.model_used` values instead
    of `None`, for the LLM-backed path.

    Returns `(result, token_usage, model_used)`:
      - `token_usage` is `None` if the call fell back to the rule-based
        planner, or if the client's response has no `usage_metadata`.
      - `model_used` is the model name that was *attempted*
        (`_resolve_model_name()`'s value) even on fallback, since that's
        still useful for cost/attempt tracking — unlike `token_usage`,
        which genuinely doesn't exist if nothing was billed.
    """
    model_name = _resolve_model_name()
    result, response = _llm_based_plan_impl(query, llm_client)
    token_usage = _extract_token_usage(response) if response is not None else None
    return result, token_usage, model_name


def _resolve_model_name() -> str:
    """Looks up the counterfactual-tier model name from CT-0.2.8's config
    module, with a hardcoded fallback so this file doesn't hard-fail to
    import if that module (and its required GEMINI_API_KEY) isn't set up
    yet in a given environment (e.g. running unit tests with a fake client)."""
    try:
        from api.config.llm_client import COUNTERFACTUAL_MODEL

        return COUNTERFACTUAL_MODEL
    except Exception:
        return "gemini-3.5-flash-lite"  # must match api/config/llm_client.py


def plan(query: str, llm_client=None) -> PlannerOutput:
    """Public planning entry point. Routes to the LLM implementation if a
    client is supplied, otherwise uses the deterministic rule-based stub."""
    if llm_client is not None:
        return llm_based_plan(query, llm_client)
    return rule_based_plan(query)


def planner_agent(input_data: dict, llm_client=None) -> dict:
    """Agent-call interface expected by the (future) instrumentation wrapper
    (CT-1.2.1): plain dict in, plain dict out, so a decorator/context-manager
    can capture `input`/`output` verbatim per CausalTrace_Data_Model.md §5.

    Expected `input_data` shape: {"query": "<customer query text>"}
    """
    query = input_data["query"]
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
