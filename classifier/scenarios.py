"""
Synthetic failure scenarios with known labels — CausalTrace (CT-3.1.2)

Expands the 4 Phase 1 seed scenarios (one per failure type, all on the same
two orders) into a grid that varies, independently:

    * the customer query      4 intents x every fixture order x 3-5 phrasings
    * the faulty node         all 5 roles (planner and executor are new)
    * the fault itself        several values per hook (wrong ids, malformed
                              amounts, wrong policies, which fields are cut)

Every scenario injects exactly ONE fault through a fault-injection hook
(agents/stage_inputs.py INJECTION_HOOKS), so its label is known by
construction: `failure_type` per the CT-3.1.1 taxonomy, and
`ground_truth_role` = the hooked node.

What "correct" means comes from an *independent oracle* (`expected_check`):
the fixture order table plus a hand-written item -> policy-category table
(`ITEM_CATEGORY`), never the pipeline's own output. `classifier.dataset`
drops any base query whose clean run disagrees with the oracle, so a
pipeline limitation can't be learned as a "correct" answer.

Not every injected fault makes the run fail (a wrong order id that happens
to share the true order's eligibility is masked). Those are kept here and
dropped by `classifier.dataset` with reason `masked`, because a run that
didn't fail has nothing to classify.

Hook -> label mapping (taxonomy precedence applied):

    tool_caller.force_order_id       wrong / unknown id   hallucinated_tool_arg
    tool_caller.force_amount         wrong number         hallucinated_tool_arg
    tool_caller.force_amount         string / bool        schema_mismatch
    retriever.force_policy_id        wrong policy         stale_retrieval
    critic.truncate_fields           cut tool fields      context_truncation
    executor.drop_context_fields     input keys unseen    context_truncation
    planner.force_query_type         misrouted query      other
    executor.force_decision          wrong decision used  other
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional

_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from classifier.taxonomy import (  # noqa: E402
    CONTEXT_TRUNCATION,
    HALLUCINATED_TOOL_ARG,
    OTHER,
    SCHEMA_MISMATCH,
    STALE_RETRIEVAL,
)
from tool_caller import _ORDER_TABLE, FIXTURE_TODAY  # noqa: E402

# ---------------------------------------------------------------------
# The oracle: what a correct support agent would answer
# ---------------------------------------------------------------------
# Written by hand from the policy corpus (Toy_Pipeline_Test_Cases.md §1),
# deliberately not imported from the retriever.
ITEM_CATEGORY = {
    "blender": "standard",
    "headphones": "electronics",
    "phone case": "electronics",
    "laptop": "electronics",
    "gift card ($25)": "gift_card",
    "desk lamp": "standard",
}
RETURN_WINDOW_DAYS = {"standard": 30, "electronics": 14, "gift_card": None}  # None = never

ELIGIBLE_TEXT = "Yes, eligible for return"
NOT_ELIGIBLE_TEXT = "No, outside the return window"
CONFIRMATION_SPEC = {
    "field": "confirmation",
    "required": ["order_id", "refund_amount", "confirmation_id", "status"],
    "types": {"order_id": "string", "refund_amount": "number",
              "confirmation_id": "string", "status": "string"},
}
POLICY_KEYWORDS = {
    "gift_card": ["gift card", "non-returnable"],
    "electronics": ["electronic", "14 days"],
    "standard": ["30 days"],
}
POLICY_IDS = {
    "standard": "standard_30_day",
    "electronics": "electronics_14_day",
    "gift_card": "gift_cards_non_returnable",
}

INTENTS = ("order_status", "return_eligibility", "policy_question", "refund")
QUERY_TYPES = ("order_status", "return_eligibility", "policy_question", "refund", "unknown")
ORDER_IDS = tuple(sorted(_ORDER_TABLE))
UNKNOWN_ORDER_IDS = ("1100", "9999")

# How a customer names each item (the article matters for the seed queries).
ITEM_PHRASE = {
    "blender": "a blender", "headphones": "headphones", "phone case": "a phone case",
    "laptop": "a laptop", "gift card ($25)": "a gift card", "desk lamp": "a desk lamp",
}

STATUS_TEMPLATES = (
    "Where's my order #{oid}?",
    "Can you track order #{oid}?",
    "What's the status of order #{oid}?",
)
RETURN_TEMPLATES = (
    "Can I return order #{oid}, {item_phrase} bought {days} days ago?",
    "Is order #{oid} ({item_phrase}) eligible for return?",
    "I'd like to send back order #{oid}, {item_phrase}.",
    "Can order #{oid} ({item_phrase}) still be returned?",
    "Am I still within the return window for order #{oid}, {item_phrase}?",
)
REFUND_TEMPLATES = (
    "Refund order #{oid}, I already confirmed eligibility.",
    "Please issue a refund for order #{oid}.",
    "I want a refund for order #{oid}, it arrived broken.",
)
POLICY_TEMPLATES = (
    "What's your return policy on {topic}?",
    "What is your policy for returning {topic}?",
    "What are the rules for {topic} returns?",
    "Tell me your returns policy for {topic}.",
    "What's your policy on {topic}?",
)
POLICY_TOPICS = {"gift_card": "gift cards", "electronics": "electronics", "standard": "regular items"}


def days_since_order(order_id: str) -> int:
    order = _ORDER_TABLE[order_id]
    return (date.fromisoformat(FIXTURE_TODAY) - date.fromisoformat(order["order_date"])).days


def is_eligible(order_id: str) -> bool:
    window = RETURN_WINDOW_DAYS[ITEM_CATEGORY[_ORDER_TABLE[order_id]["item"]]]
    return window is not None and days_since_order(order_id) <= window


def expected_check(intent: str, *, order_id: Optional[str] = None, category: Optional[str] = None):
    """(correctness_check_type, correctness_check_spec) for a base query."""
    if intent == "order_status":
        order = _ORDER_TABLE[order_id]
        return "contains_keyword", {"keywords": [order["order_id"], order["status"]]}
    if intent == "return_eligibility":
        return "exact_match", {"expected_value": ELIGIBLE_TEXT if is_eligible(order_id) else NOT_ELIGIBLE_TEXT}
    if intent == "policy_question":
        return "contains_keyword", {"keywords": list(POLICY_KEYWORDS[category])}
    if intent == "refund":
        return "schema_valid", dict(CONFIRMATION_SPEC)
    raise ValueError(f"unknown intent {intent!r}")


# ---------------------------------------------------------------------
# Scenarios
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class BaseQuery:
    group: str            # stable id, the unit of grouped cross-validation
    intent: str
    query: str
    order_id: Optional[str] = None
    category: Optional[str] = None


@dataclass
class Scenario:
    name: str
    group: str
    intent: str
    query: str
    correctness_check_type: str
    correctness_check_spec: dict
    pipeline_kwargs: dict = field(default_factory=dict)
    failure_type: Optional[str] = None      # None = golden (no fault)
    ground_truth_role: Optional[str] = None
    hook: Optional[str] = None              # "role.key"
    order_id: Optional[str] = None
    category: Optional[str] = None

    @property
    def golden(self) -> bool:
        return self.failure_type is None

    def as_test_case(self) -> dict:
        """The shape causal_engine expects (cases.py / test_cases rows)."""
        return {
            "name": self.name,
            "category": "golden" if self.golden else "injected_failure",
            "failure_type": self.failure_type,
            "query": self.query,
            "pipeline_kwargs": dict(self.pipeline_kwargs),
            "correctness_check_type": self.correctness_check_type,
            "correctness_check_spec": self.correctness_check_spec,
            "ground_truth_blamed_node_role": self.ground_truth_role,
        }

    def to_dict(self) -> dict:
        return {
            "name": self.name, "group": self.group, "intent": self.intent, "query": self.query,
            "correctness_check_type": self.correctness_check_type,
            "correctness_check_spec": self.correctness_check_spec,
            "pipeline_kwargs": self.pipeline_kwargs, "failure_type": self.failure_type,
            "ground_truth_role": self.ground_truth_role, "hook": self.hook,
            "order_id": self.order_id, "category": self.category,
        }


def base_queries() -> list[BaseQuery]:
    out = []
    for oid in ORDER_IDS:
        item = _ORDER_TABLE[oid]["item"]
        fmt = {"oid": oid, "item_phrase": ITEM_PHRASE[item], "days": days_since_order(oid)}
        for i, t in enumerate(STATUS_TEMPLATES):
            out.append(BaseQuery(f"order_status:{oid}:t{i}", "order_status", t.format(**fmt), order_id=oid))
        for i, t in enumerate(RETURN_TEMPLATES):
            out.append(BaseQuery(f"return_eligibility:{oid}:t{i}", "return_eligibility", t.format(**fmt),
                                 order_id=oid))
        for i, t in enumerate(REFUND_TEMPLATES):
            out.append(BaseQuery(f"refund:{oid}:t{i}", "refund", t.format(**fmt), order_id=oid))
    for cat, topic in POLICY_TOPICS.items():
        for i, t in enumerate(POLICY_TEMPLATES):
            out.append(BaseQuery(f"policy_question:{cat}:t{i}", "policy_question", t.format(topic=topic),
                                 category=cat))
    return out


def _malformed_amounts(total: float) -> list:
    """Wrongly typed / formatted refund amounts (schema_mismatch)."""
    return [f"{total:.2f} dollars", f"${total:.2f}", f"{total:.2f} USD",
            f"{total:.2f}".replace(".", ","), str(total), True]


def _wrong_amounts(total: float) -> list:
    """Well-typed but invented refund amounts (hallucinated_tool_arg)."""
    return [0.0, round(total + 10.0, 2), round(total / 2, 2)]


def _faults_for(bq: BaseQuery) -> list[tuple[str, str, str, object]]:
    """(failure_type, role, hook key, hook value) for one base query."""
    faults = []
    other_ids = [o for o in ORDER_IDS if o != bq.order_id] + list(UNKNOWN_ORDER_IDS)
    misroutes = [qt for qt in QUERY_TYPES if qt not in (bq.intent, "refund")]  # never misroute INTO a refund

    if bq.intent in ("order_status", "return_eligibility", "refund"):
        faults += [(HALLUCINATED_TOOL_ARG, "tool_caller", "force_order_id", o) for o in other_ids]
    if bq.intent == "refund":
        total = _ORDER_TABLE[bq.order_id]["order_total"]
        faults += [(SCHEMA_MISMATCH, "tool_caller", "force_amount", a) for a in _malformed_amounts(total)]
        faults += [(HALLUCINATED_TOOL_ARG, "tool_caller", "force_amount", a) for a in _wrong_amounts(total)]

    if bq.intent in ("return_eligibility", "policy_question"):
        if bq.intent == "policy_question":
            true_policy = POLICY_IDS[bq.category]
        else:
            true_policy = POLICY_IDS[ITEM_CATEGORY[_ORDER_TABLE[bq.order_id]["item"]]]
        faults += [(STALE_RETRIEVAL, "retriever", "force_policy_id", p)
                   for p in POLICY_IDS.values() if p != true_policy]

    if bq.intent == "return_eligibility":
        faults += [(CONTEXT_TRUNCATION, "critic", "truncate_fields", f)
                   for f in (["order_date"], ["order_date", "status"], ["order_date", "item"])]
    if bq.intent == "refund":
        faults += [(CONTEXT_TRUNCATION, "critic", "truncate_fields", f)
                   for f in (["refund_amount"], ["refund_amount", "status"])]

    executor_drops = {
        "order_status": [["tool_result"]],
        "return_eligibility": [["decision"], ["decision", "reasoning"]],
        "policy_question": [["policy_text"]],
        "refund": [["tool_result"], ["decision"]],
    }[bq.intent]
    faults += [(CONTEXT_TRUNCATION, "executor", "drop_context_fields", f) for f in executor_drops]

    wrong_decisions = {
        "return_eligibility": ["eligible", "not_eligible", "unable_to_evaluate"],
        "refund": ["refund_mismatch", "unable_to_evaluate"],
    }.get(bq.intent, [])
    faults += [(OTHER, "executor", "force_decision", d) for d in wrong_decisions]
    faults += [(OTHER, "planner", "force_query_type", qt) for qt in misroutes]
    return faults


def _value_slug(value) -> str:
    text = "-".join(map(str, value)) if isinstance(value, list) else str(value)
    return "".join(c if c.isalnum() or c in ".-_" else "_" for c in text)


def generate_scenarios() -> list[Scenario]:
    """Every golden base query plus every single-fault variant of it.
    Deterministic: same list, same order, every call."""
    scenarios = []
    for bq in base_queries():
        check_type, spec = expected_check(bq.intent, order_id=bq.order_id, category=bq.category)
        common = dict(group=bq.group, intent=bq.intent, query=bq.query, correctness_check_type=check_type,
                      correctness_check_spec=spec, order_id=bq.order_id, category=bq.category)
        scenarios.append(Scenario(name=f"{bq.group}:golden", **common))
        for failure_type, role, key, value in _faults_for(bq):
            scenarios.append(Scenario(
                name=f"{bq.group}:{role}.{key}={_value_slug(value)}",
                pipeline_kwargs={key: value}, failure_type=failure_type, ground_truth_role=role,
                hook=f"{role}.{key}", **common,
            ))
    names = [s.name for s in scenarios]
    if len(names) != len(set(names)):  # pragma: no cover - guards the naming scheme
        raise AssertionError("scenario names are not unique")
    return scenarios


def seed_matches(scenario: Scenario, cases) -> Optional[str]:
    """Name of the Phase 1 seed case this scenario reproduces exactly, if any."""
    for c in cases:
        if c["query"] == scenario.query and c["pipeline_kwargs"] == scenario.pipeline_kwargs:
            return c["name"]
    return None


__all__ = [
    "BaseQuery", "ITEM_CATEGORY", "Scenario", "base_queries", "days_since_order", "expected_check",
    "generate_scenarios", "is_eligible", "seed_matches",
]
