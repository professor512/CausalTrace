"""
Retriever agent — CausalTrace toy pipeline (CT-1.1.2, instrumented per CT-1.2.4)
"""

from __future__ import annotations

import json
import re
import warnings
from dataclasses import dataclass, field
from typing import Any, List, Optional

from instrumentation.instrument import instrument

AGENT_ROLE = "retriever"


@dataclass(frozen=True)
class PolicyDoc:
    policy_id: str
    category: str
    text: str
    keywords: tuple


POLICY_CORPUS: tuple = (
    PolicyDoc(
        policy_id="standard_30_day",
        category="standard",
        text=(
            "Most items may be returned within 30 days of purchase for a "
            "full refund."
        ),
        keywords=("return", "returns", "refund", "30 day", "30-day"),
    ),
    PolicyDoc(
        policy_id="electronics_14_day",
        category="electronics",
        text=(
            "Electronic items (for example headphones, chargers, cables, "
            "laptops, and phones) may only be returned within 14 days of "
            "purchase."
        ),
        keywords=(
            "headphone", "headphones", "electronic", "electronics",
            "charger", "cable", "laptop", "phone", "14 day", "14-day",
        ),
    ),
    PolicyDoc(
        policy_id="gift_cards_non_returnable",
        category="gift_card",
        text="Gift cards are non-returnable and non-refundable under any circumstances.",
        keywords=("gift card", "gift cards", "giftcard"),
    ),
)

_POLICY_BY_ID = {doc.policy_id: doc for doc in POLICY_CORPUS}
_DEFAULT_POLICY_ID = "standard_30_day"


RETRIEVER_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "policy_id": {
            "type": "string",
            "enum": [doc.policy_id for doc in POLICY_CORPUS],
        },
        "category": {"type": "string"},
        "policy_text": {"type": "string"},
        "matched_keywords": {
            "type": "array",
            "items": {"type": "string"},
        },
        "match_score": {"type": "number"},
        "raw_query": {"type": "string"},
    },
    "required": [
        "policy_id",
        "category",
        "policy_text",
        "matched_keywords",
        "match_score",
        "raw_query",
    ],
    "additionalProperties": False,
}


@dataclass
class RetrieverOutput:
    policy_id: str
    category: str
    policy_text: str
    matched_keywords: List[str] = field(default_factory=list)
    match_score: float = 0.0
    raw_query: str = ""

    def to_dict(self) -> dict:
        return {
            "policy_id": self.policy_id,
            "category": self.category,
            "policy_text": self.policy_text,
            "matched_keywords": self.matched_keywords,
            "match_score": self.match_score,
            "raw_query": self.raw_query,
        }


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def _score_doc(query_norm: str, doc: PolicyDoc):
    matched = [kw for kw in doc.keywords if kw in query_norm]
    return float(len(matched)), matched


def keyword_based_retrieve(
    query: str, force_policy_id: Optional[str] = None
) -> RetrieverOutput:
    if force_policy_id is not None:
        doc = _POLICY_BY_ID[force_policy_id]
        query_norm = _normalize(query)
        score, matched = _score_doc(query_norm, doc)
        return RetrieverOutput(
            policy_id=doc.policy_id,
            category=doc.category,
            policy_text=doc.text,
            matched_keywords=matched,
            match_score=score,
            raw_query=query,
        )

    query_norm = _normalize(query)
    best_doc = None
    best_score = -1.0
    best_matched: List[str] = []

    for doc in POLICY_CORPUS:
        score, matched = _score_doc(query_norm, doc)
        if score > best_score:
            best_doc, best_score, best_matched = doc, score, matched

    if best_doc is None or best_score <= 0.0:
        best_doc = _POLICY_BY_ID[_DEFAULT_POLICY_ID]
        best_score = 0.0
        best_matched = []

    return RetrieverOutput(
        policy_id=best_doc.policy_id,
        category=best_doc.category,
        policy_text=best_doc.text,
        matched_keywords=best_matched,
        match_score=best_score,
        raw_query=query,
    )


def retrieve(query: str, force_policy_id: Optional[str] = None, llm_client=None) -> RetrieverOutput:
    if force_policy_id is not None:
        return keyword_based_retrieve(query, force_policy_id=force_policy_id)
    if llm_client is not None:
        return llm_based_retrieve(query, llm_client)
    return keyword_based_retrieve(query)


_RETRIEVER_PROMPT_TEMPLATE = """You are the retriever agent in an \
e-commerce customer-support pipeline. Read the customer's query and decide \
which ONE return/refund policy applies.

Choose policy_id from exactly these three options:
- "standard_30_day": the general 30-day return policy — applies unless a \
more specific policy below applies
- "electronics_14_day": for electronic items (headphones, chargers, \
cables, laptops, phones) — a stricter 14-day window
- "gift_cards_non_returnable": for gift cards — non-returnable under any \
circumstances

Respond with ONLY a JSON object with one key: policy_id. No other text.

Customer query: "{query}"
"""


def _llm_based_retrieve_impl(
    query: str, llm_client
) -> tuple[RetrieverOutput, Optional[Any]]:
    try:
        model_name = _resolve_model_name()
        prompt = _RETRIEVER_PROMPT_TEMPLATE.format(query=query)
        response = llm_client.models.generate_content(
            model=model_name,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        parsed = json.loads(response.text)
        policy_id = parsed["policy_id"]

        if policy_id not in _POLICY_BY_ID:
            raise ValueError(f"model returned unknown policy_id: {policy_id!r}")

        doc = _POLICY_BY_ID[policy_id]
        result = RetrieverOutput(
            policy_id=doc.policy_id,
            category=doc.category,
            policy_text=doc.text,
            matched_keywords=[],
            match_score=1.0,
            raw_query=query,
        )
        return result, response
    except Exception as exc:  # noqa: BLE001
        warnings.warn(
            f"llm_based_retrieve failed ({exc!r}); falling back to keyword_based_retrieve.",
            RuntimeWarning,
        )
        return keyword_based_retrieve(query), None


def llm_based_retrieve(query: str, llm_client) -> RetrieverOutput:
    result, _response = _llm_based_retrieve_impl(query, llm_client)
    return result


def llm_based_retrieve_with_usage(
    query: str, llm_client
) -> tuple[RetrieverOutput, Optional[dict], Optional[str]]:
    model_name = _resolve_model_name()
    result, response = _llm_based_retrieve_impl(query, llm_client)
    token_usage = _extract_token_usage(response) if response is not None else None
    return result, token_usage, model_name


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


# --------------------------------------------------------------------------
# CT-1.2.4 — instrumented at the definition site, same rationale as
# planner_agent above. `force_policy_id` (CT-1.1.10's injection hook) is
# captured verbatim in `input`, exactly as it should be for the causal
# engine to later replay against.
# --------------------------------------------------------------------------
@instrument(AGENT_ROLE, RETRIEVER_OUTPUT_SCHEMA)
def retriever_agent(input_data: dict, llm_client=None) -> dict:
    query = input_data["raw_query"]
    force_policy_id = input_data.get("force_policy_id")
    result = retrieve(query, force_policy_id=force_policy_id, llm_client=llm_client)
    return result.to_dict()
