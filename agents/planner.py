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

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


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


def llm_based_plan(query: str, llm_client) -> PlannerOutput:
    """Extension point for CT-0.2.8's provider decision.

    `llm_client` is expected to expose a `.complete(prompt: str) -> str`
    method returning JSON matching PLANNER_OUTPUT_SCHEMA. Left unimplemented
    (raises) until a provider is chosen — callers should use
    `plan(query)` below, which falls back to the rule-based path when no
    client is supplied, rather than calling this directly.
    """
    raise NotImplementedError(
        "LLM-backed planning is a post-CT-0.2.8 upgrade; "
        "use rule_based_plan() or plan() without an llm_client for now."
    )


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
