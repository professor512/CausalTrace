"""
Retriever agent — CausalTrace toy pipeline (CT-1.1.2)

Role (per CausalTrace_Toy_Pipeline_Test_Cases.md §1):
    Looks up refund/return policy text from a small fixed corpus (3 short
    policy docs: standard 30-day window, electronics 14-day exception,
    gift-card non-returnable) and returns the policy snippet(s) relevant to
    the customer's query. No live/external search — scope doc §3.1 requires
    a fixed corpus, not a real retrieval integration.

This is a "simple vector/keyword lookup" implementation per CT-1.1.2: no
embedding model or vector DB dependency is required for v1. Matching is done
via keyword-overlap scoring against each fixed doc, which is enough to
resolve the two policy branches golden-2/golden-3 depend on and the
gift-card branch golden-4 depends on. A pluggable embedding-backed hook is
noted as an extension point but is NOT the default — keyword scoring is, so
the toy pipeline stays runnable without any provider/API key decision.

Design notes tying this to other project docs:
    - Output shape matches RETRIEVER_OUTPUT_SCHEMA, which is what gets
      captured as this node's `expected_output_schema` in the data model
      (CausalTrace_Data_Model.md §5) once instrumentation (CT-1.2.*) wraps
      this function.
    - The `agent_role` constant matches the fixed taxonomy in
      CausalTrace_Data_Model.md §5 (`retriever`).
    - `policy_id` values line up 1:1 with the fixed corpus described in
      CausalTrace_Toy_Pipeline_Test_Cases.md §1, and this is the exact node
      the CT-1.1.10 "stale retrieval" failure scenario corrupts (forcing
      `standard_30_day` to be returned for an electronics query instead of
      `electronics_14_day` — see `force_policy_id` below).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional


AGENT_ROLE = "retriever"


# --------------------------------------------------------------------------
# Fixed corpus (CausalTrace_Toy_Pipeline_Test_Cases.md §1)
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class PolicyDoc:
    policy_id: str
    category: str
    text: str
    # Keywords that raise this doc's match score when present in the query.
    keywords: tuple


POLICY_CORPUS: tuple[PolicyDoc, ...] = (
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


# --------------------------------------------------------------------------
# Output schema — captured as Node.expected_output_schema at instrumentation
# time (CausalTrace_System_Architecture.md §3), so the causal engine can
# later generate a schema-constrained "corrected" substitute for this node
# (CT-2.1.2).
# --------------------------------------------------------------------------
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


def _score_doc(query_norm: str, doc: PolicyDoc) -> tuple[float, List[str]]:
    """Simple keyword-overlap scoring: score is the count of the doc's
    keywords found as substrings in the (normalized) query. This is the
    "keyword lookup" half of CT-1.1.2 — no embeddings required for v1."""
    matched = [kw for kw in doc.keywords if kw in query_norm]
    return float(len(matched)), matched


def keyword_based_retrieve(
    query: str, force_policy_id: Optional[str] = None
) -> RetrieverOutput:
    """Deterministic keyword-lookup retrieval. Default implementation for v1.

    Scores the query against every doc in POLICY_CORPUS and returns the
    highest-scoring match. Ties and no-match both fall back to the standard
    30-day policy (`_DEFAULT_POLICY_ID`) — a return/refund query with no
    stronger signal should default to the general policy rather than return
    nothing, matching golden-1/golden-2's expected flow.

    `force_policy_id`: dev/test-only override that bypasses scoring and
    returns a specific corpus doc regardless of the query. This is the exact
    hook the CT-1.1.10 "stale retrieval" failure-injection scenario uses to
    force `standard_30_day` on a golden-3-style electronics query — the
    corruption lives at the call site (test harness), not in this function's
    normal control flow, so `keyword_based_retrieve` itself stays correct
    and the failure is a deliberate override, not a hidden bug.
    """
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

    best_doc: Optional[PolicyDoc] = None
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


def retrieve(query: str, force_policy_id: Optional[str] = None) -> RetrieverOutput:
    """Public retrieval entry point. Keyword-based lookup is the only v1
    implementation — no embedding-backed path is wired up yet, since the
    fixed 3-doc corpus doesn't need one; kept as a single entry point so an
    embedding-based `vector_based_retrieve` can be swapped in later without
    changing the agent's public interface, matching the pattern used in
    planner.py's `plan()`."""
    return keyword_based_retrieve(query, force_policy_id=force_policy_id)


def retriever_agent(input_data: dict) -> dict:
    """Agent-call interface expected by the (future) instrumentation wrapper
    (CT-1.2.1): plain dict in, plain dict out, so a decorator/context-manager
    can capture `input`/`output` verbatim per CausalTrace_Data_Model.md §5.

    Expected `input_data` shape (planner's output feeds this directly, per
    CausalTrace_System_Architecture.md §2's pipeline flow):
        {"raw_query": "<customer query text>", ...other planner fields...}

    `force_policy_id` may optionally be included in `input_data` — this is
    how the pipeline orchestrator (CT-1.1.6) injects the CT-1.1.10 stale
    retrieval failure scenario without this agent needing any failure-aware
    branching logic of its own.
    """
    query = input_data["raw_query"]
    force_policy_id = input_data.get("force_policy_id")
    result = retrieve(query, force_policy_id=force_policy_id)
    return result.to_dict()


if __name__ == "__main__":
    import json

    sample_queries = [
        "Can I return order #1042, a blender bought 10 days ago?",
        "Can I return order #1055, headphones bought 20 days ago?",
        "What's your return policy on gift cards?",
    ]
    for q in sample_queries:
        out = retriever_agent({"raw_query": q})
        print(json.dumps({"query": q, "output": out}, indent=2))

    # Demonstrates the CT-1.1.10 stale-retrieval override on a golden-3-style
    # query: forces the standard policy instead of the correct electronics
    # exception, so downstream critic wrongly approves the return.
    stale = retriever_agent(
        {
            "raw_query": "Can I return order #1055, headphones bought 20 days ago?",
            "force_policy_id": "standard_30_day",
        }
    )
    print(json.dumps({"scenario": "injected-stale-retrieval-1", "output": stale}, indent=2))
