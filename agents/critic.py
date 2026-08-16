"""
Critic agent — CausalTrace toy pipeline (CT-1.1.4)

Role (per CausalTrace_Toy_Pipeline_Test_Cases.md §1):
    Checks the tool-caller's proposed action against the retrieved policy
    (e.g. "is this order within the return window?") before it's finalized,
    and — for refund queries — checks the proposed refund amount against
    the order's actual total. This is the pipeline's rubric-check step,
    sitting between tool_caller and executor.

This is a "simple rubric" implementation per CT-1.1.4: fully deterministic,
no LLM call required, so the toy pipeline stays runnable end-to-end without
a provider/API key decision. It follows the same shape as planner.py,
retriever.py, and tool_caller.py — plain dict in, plain dict out — and the
same dev/test-only override pattern those modules use for failure
injection (`force_policy_id`, `force_order_id`, `force_amount`), here via
`truncate_fields`.

Design notes tying this to other project docs:
    - Output shape matches CRITIC_OUTPUT_SCHEMA, which is what gets
      captured as this node's `expected_output_schema` in the data model
      (CausalTrace_Data_Model.md §5) once instrumentation (CT-1.2.*) wraps
      this function.
    - The `agent_role` constant matches the fixed taxonomy in
      CausalTrace_Data_Model.md §5 (`critic`).
    - Reuses `tool_caller.py`'s `_ORDER_TABLE` / `FIXTURE_TODAY` as the
      single source of truth for order dates/totals rather than
      duplicating that fixture here — CausalTrace_Toy_Pipeline_Test_Cases.md
      §1 defines exactly one mock order table, and this module treats it
      as read-only reference data (no new tool call, no side effect; the
      critic is *checking* the tool-caller's work, not repeating it).
    - This is the exact node CT-1.1.11 (context truncation) corrupts: its
      input is truncated so `order_date` (and, in the doc's example,
      everything but `order_id`/`item`) never reaches the critic, so it
      can't compute the return window and falls back to a conservative
      default rather than the correct eligibility answer. See
      `truncate_fields` below — the injection hook lives at the call site,
      matching the pattern used for `force_policy_id`/`force_order_id`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List, Optional

from tool_caller import _ORDER_TABLE, FIXTURE_TODAY  # single source of truth for order data


AGENT_ROLE = "critic"


# --------------------------------------------------------------------------
# Return-window rubric, keyed by retriever policy category
# (CausalTrace_Toy_Pipeline_Test_Cases.md §1: standard 30-day, electronics
# 14-day exception, gift cards non-returnable).
# --------------------------------------------------------------------------
_RETURN_WINDOW_DAYS = {
    "standard": 30,
    "electronics": 14,
    "gift_card": 0,  # non-returnable regardless of days since purchase
}
_DEFAULT_WINDOW_DAYS = _RETURN_WINDOW_DAYS["standard"]


# --------------------------------------------------------------------------
# Output schema — captured as Node.expected_output_schema at instrumentation
# time (CausalTrace_System_Architecture.md §3), so the causal engine can
# later generate a schema-constrained "corrected" substitute for this node
# (CT-2.1.2).
# --------------------------------------------------------------------------
CRITIC_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {
            "type": "string",
            "enum": [
                "pass_through",
                "eligible",
                "not_eligible",
                "refund_confirmed",
                "refund_mismatch",
                "unable_to_evaluate",
            ],
        },
        "reasoning": {"type": "string"},
        "query_type": {"type": "string"},
        "order_id": {"type": ["string", "null"]},
        "policy_id": {"type": ["string", "null"]},
        "return_window_days": {"type": ["number", "null"]},
        "days_since_order": {"type": ["integer", "null"]},
        "used_fallback": {"type": "boolean"},
        "raw_query": {"type": "string"},
    },
    "required": [
        "decision",
        "reasoning",
        "query_type",
        "order_id",
        "policy_id",
        "return_window_days",
        "days_since_order",
        "used_fallback",
        "raw_query",
    ],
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
        return {
            "decision": self.decision,
            "reasoning": self.reasoning,
            "query_type": self.query_type,
            "order_id": self.order_id,
            "policy_id": self.policy_id,
            "return_window_days": self.return_window_days,
            "days_since_order": self.days_since_order,
            "used_fallback": self.used_fallback,
            "raw_query": self.raw_query,
        }


def _evaluate_return_eligibility(
    policy_id: Optional[str],
    category: Optional[str],
    tool_result: Optional[dict],
) -> tuple[str, str, Optional[float], Optional[int], bool]:
    """Rubric: is the order within the policy's return window?

    Returns (decision, reasoning, return_window_days, days_since_order,
    used_fallback).
    """
    window = _RETURN_WINDOW_DAYS.get(category or "", _DEFAULT_WINDOW_DAYS)

    if category == "gift_card":
        return (
            "not_eligible",
            f"policy '{policy_id}' marks this category as non-returnable",
            float(window),
            None,
            False,
        )

    order_date = (tool_result or {}).get("order_date")
    if not order_date:
        # CT-1.1.11: order_date missing (e.g. truncated from tool_caller's
        # output). Without it we can't compute days_since_order, so we
        # cannot honestly evaluate the window. Rather than guess "eligible"
        # with no evidence, default conservatively to "not_eligible" and
        # flag the fallback — this is a deliberate wrong-answer-by-omission,
        # not a crash, so the causal engine has a real (incorrect) node
        # output to later replay against.
        return (
            "not_eligible",
            "order_date missing from tool_caller output; defaulting to "
            "not_eligible pending manual review",
            float(window),
            None,
            True,
        )

    days_since = (date.fromisoformat(FIXTURE_TODAY) - date.fromisoformat(order_date)).days
    eligible = days_since <= window
    decision = "eligible" if eligible else "not_eligible"
    reasoning = (
        f"{days_since} day(s) since purchase vs a {window}-day window "
        f"for policy '{policy_id}'"
    )
    return decision, reasoning, float(window), days_since, False


def _evaluate_refund(
    order_id: Optional[str],
    tool_result: Optional[dict],
    tool_error: Optional[str],
) -> tuple[str, str]:
    """Rubric: does the proposed refund amount match the order's actual
    total? Reads `order_total` from the shared order fixture
    (`tool_caller._ORDER_TABLE`) rather than trusting the tool-caller's
    proposed amount at face value — that's the whole point of a check.
    """
    if tool_error:
        return "refund_mismatch", f"tool_caller reported an error: {tool_error}"

    if not tool_result:
        return "refund_mismatch", "no refund confirmation returned by tool_caller"

    order = _ORDER_TABLE.get(str(order_id)) if order_id is not None else None
    if order is None:
        return "unable_to_evaluate", f"no fixture order found for order_id {order_id!r}"

    refund_amount = tool_result.get("refund_amount")
    if refund_amount is None or isinstance(refund_amount, bool) or not isinstance(
        refund_amount, (int, float)
    ):
        return (
            "refund_mismatch",
            f"refund_amount missing or non-numeric in tool result: {refund_amount!r}",
        )

    expected_total = order["order_total"]
    matches = abs(float(refund_amount) - float(expected_total)) < 1e-6
    if matches:
        return "refund_confirmed", f"refund_amount {refund_amount} matches order_total {expected_total}"
    return (
        "refund_mismatch",
        f"refund_amount {refund_amount} does not match order_total {expected_total}",
    )


def evaluate(
    query_type: str,
    order_id: Optional[str],
    policy_id: Optional[str],
    category: Optional[str],
    tool_result: Optional[dict],
    tool_error: Optional[str],
) -> CriticOutput:
    """Core rubric dispatch, by query_type (mirrors planner.py's QueryType
    values so golden/failure test cases can drive this directly).

    - order_status / policy_question: no eligibility or refund check
      applies — nothing for the critic to validate beyond "the upstream
      step ran," so it passes the run through unchanged (golden-1,
      golden-4).
    - return_eligibility: checks the order against the retrieved policy's
      return window (golden-2, golden-3; corrupted by CT-1.1.10 upstream
      and CT-1.1.11 at this node).
    - refund: checks the proposed refund amount against the order's actual
      total (golden-5; corrupted by CT-1.1.9 upstream).
    - anything else: no rubric defined for v1 — flagged rather than guessed.
    """
    if query_type in ("order_status", "policy_question"):
        return CriticOutput(
            decision="pass_through",
            reasoning=f"query_type '{query_type}' has no eligibility/refund rubric to apply",
            query_type=query_type,
            order_id=order_id,
            policy_id=policy_id,
            return_window_days=None,
            days_since_order=None,
            used_fallback=False,
        )

    if query_type == "return_eligibility":
        decision, reasoning, window, days_since, used_fallback = _evaluate_return_eligibility(
            policy_id, category, tool_result
        )
        return CriticOutput(
            decision=decision,
            reasoning=reasoning,
            query_type=query_type,
            order_id=order_id,
            policy_id=policy_id,
            return_window_days=window,
            days_since_order=days_since,
            used_fallback=used_fallback,
        )

    if query_type == "refund":
        decision, reasoning = _evaluate_refund(order_id, tool_result, tool_error)
        return CriticOutput(
            decision=decision,
            reasoning=reasoning,
            query_type=query_type,
            order_id=order_id,
            policy_id=policy_id,
            return_window_days=None,
            days_since_order=None,
            used_fallback=False,
        )

    return CriticOutput(
        decision="unable_to_evaluate",
        reasoning=f"no rubric defined for query_type '{query_type}'",
        query_type=query_type,
        order_id=order_id,
        policy_id=policy_id,
        return_window_days=None,
        days_since_order=None,
        used_fallback=False,
    )


def critic_agent(input_data: dict, truncate_fields: Optional[List[str]] = None) -> dict:
    """Agent-call interface expected by the (future) instrumentation wrapper
    (CT-1.2.1): plain dict in, plain dict out, so a decorator/context-manager
    can capture `input`/`output` verbatim per CausalTrace_Data_Model.md §5.

    Expected `input_data` shape (the orchestrator, CT-1.1.6, is responsible
    for assembling this from planner/retriever/tool_caller outputs per the
    pipeline flow in CausalTrace_System_Architecture.md §2):
        {
          "query_type": "...",          # from planner
          "order_id": "...",            # from planner
          "raw_query": "...",           # from planner
          "policy_id": "...",           # from retriever, if it ran
          "category": "...",            # from retriever, if it ran
          "tool_result": {...} | None,  # tool_caller's "result" field
          "tool_error": "..." | None,   # tool_caller's "error" field
        }

    `truncate_fields`: dev/test-only override — a list of keys to strip
    from `tool_result` before evaluation. This is the exact hook CT-1.1.11's
    context-truncation scenario uses (e.g. `truncate_fields=["order_date",
    "status"]` leaves only `order_id`/`item` intact, matching the doc's
    description). Like retriever.py's `force_policy_id` and tool_caller.py's
    `force_order_id`/`force_amount`, the corruption lives at the call site,
    not in this function's normal (correct) control flow.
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

    result = evaluate(
        query_type=query_type,
        order_id=order_id,
        policy_id=policy_id,
        category=category,
        tool_result=tool_result,
        tool_error=tool_error,
    )
    result.raw_query = raw_query
    return result.to_dict()


if __name__ == "__main__":
    import json

    from planner import planner_agent
    from retriever import retriever_agent
    from tool_caller import tool_caller_agent

    def run_golden(query: str) -> None:
        planner_out = planner_agent({"query": query})
        retriever_out = (
            retriever_agent({"raw_query": planner_out["raw_query"]})
            if planner_out["needs_policy_lookup"]
            else None
        )
        tool_out = (
            tool_caller_agent({**planner_out})
            if planner_out["needs_order_lookup"]
            else None
        )
        critic_input = {
            **planner_out,
            "policy_id": retriever_out["policy_id"] if retriever_out else None,
            "category": retriever_out["category"] if retriever_out else None,
            "tool_result": tool_out["result"] if tool_out else None,
            "tool_error": tool_out["error"] if tool_out else None,
        }
        critic_out = critic_agent(critic_input)
        print(json.dumps({"query": query, "critic_output": critic_out}, indent=2))

    for q in [
        "Where's my order #1042?",  # golden-1 -> pass_through
        "Can I return order #1042, a blender bought 10 days ago?",  # golden-2 -> eligible
        "Can I return order #1055, headphones bought 20 days ago?",  # golden-3 -> not_eligible
        "What's your return policy on gift cards?",  # golden-4 -> pass_through
        "Refund order #1042, I already confirmed eligibility.",  # golden-5 -> refund_confirmed
    ]:
        run_golden(q)

    # CT-1.1.11 — context truncation: golden-2's tool_result is truncated so
    # order_date (and status) never reach the critic; only order_id/item
    # survive. The critic can't compute the return window and falls back
    # to an incorrect "not_eligible" default rather than the correct
    # "eligible" answer.
    planner_out = planner_agent(
        {"query": "Can I return order #1042, a blender bought 10 days ago?"}
    )
    tool_out = tool_caller_agent({**planner_out})
    truncated_critic_out = critic_agent(
        {
            **planner_out,
            "policy_id": "standard_30_day",
            "category": "standard",
            "tool_result": tool_out["result"],
            "tool_error": tool_out["error"],
        },
        truncate_fields=["order_date", "status"],
    )
    print(
        json.dumps(
            {"scenario": "injected-context-truncation-1", "critic_output": truncated_critic_out},
            indent=2,
        )
    )
