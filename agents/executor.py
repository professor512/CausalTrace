"""
Executor agent — CausalTrace toy pipeline (CT-1.1.5)

Role (per CausalTrace_Toy_Pipeline_Test_Cases.md §1):
    Produces the final customer-facing response. Sits at the end of the
    pipeline (planner -> retriever -> tool_caller -> critic -> executor)
    and turns the critic's decision (plus whatever upstream context is
    relevant) into the text/object the customer actually sees.

This is fully deterministic for v1, same as planner.py, retriever.py,
tool_caller.py, and critic.py — no LLM call required, so the toy pipeline
stays runnable end-to-end without a provider/API key decision. Plain dict
in, plain dict out, matching every other agent's interface.

Design notes tying this to other project docs:
    - Output shape matches EXECUTOR_OUTPUT_SCHEMA, which is what gets
      captured as this node's `expected_output_schema` in the data model
      (CausalTrace_Data_Model.md §5) once instrumentation (CT-1.2.*) wraps
      this function.
    - The `agent_role` constant matches the fixed taxonomy in
      CausalTrace_Data_Model.md §5 (`executor`).
    - `response_text` is what the golden test cases' `exact_match` and
      `contains_keyword` correctness checks
      (CausalTrace_Toy_Pipeline_Test_Cases.md §2) run against; `confirmation`
      is what golden-5's `schema_valid` check runs against. Together they
      form `Run.final_output` (CausalTrace_Data_Model.md §4) — this agent's
      output dict *is* that final_output verbatim, no further transform.
    - Text is deliberately built from upstream fields (critic decision,
      tool_result, policy_text) rather than re-deriving anything itself —
      the executor has no rubric logic of its own; that lives in critic.py.
      This keeps the failure-injection story clean: whichever upstream node
      (CT-1.1.8–CT-1.1.11) is corrupted, the executor faithfully reports
      whatever it was handed, so the wrong final output traces back to the
      actual corrupted node rather than to executor-side guessing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


AGENT_ROLE = "executor"


# --------------------------------------------------------------------------
# Fixed customer-facing strings. golden-2/golden-3 (and the CT-1.1.10/
# CT-1.1.11 scenarios that corrupt their upstream nodes) are `exact_match`
# checks against these two strings verbatim
# (CausalTrace_Toy_Pipeline_Test_Cases.md §2) — keep them as named
# constants so nothing downstream can accidentally drift from the doc.
# --------------------------------------------------------------------------
_ELIGIBLE_TEXT = "Yes, eligible for return"
_NOT_ELIGIBLE_TEXT = "No, outside the return window"


# --------------------------------------------------------------------------
# Output schema — captured as Node.expected_output_schema at instrumentation
# time (CausalTrace_System_Architecture.md §3). `confirmation` is populated
# only for successful refunds; every other query_type leaves it null and
# relies on `response_text` instead.
# --------------------------------------------------------------------------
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
    """golden-1: response must contain the order's actual status and
    order_id from the fixture (`contains_keyword` check) — pull both
    straight from tool_caller's result rather than reformatting them, so
    the keyword check has something literal to find."""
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
    """golden-4: response must state gift cards are non-returnable
    (`contains_keyword`) — pass_through decisions for policy_question
    just surface whatever the retriever found, verbatim. If retrieval
    somehow didn't run, fall back to a generic message rather than
    inventing policy text."""
    if policy_text:
        return policy_text
    return "We don't have policy details for that right now — please contact support."


def _render_return_eligibility(decision: str, reasoning: str) -> str:
    """golden-2/golden-3 and their CT-1.1.10/CT-1.1.11 failure-injected
    counterparts: exact_match against one of the two fixed strings above
    when the critic reached a real eligible/not_eligible verdict. If the
    critic couldn't evaluate at all (`unable_to_evaluate`), surface its
    reasoning instead of forcing a fixed string that would misrepresent
    what actually happened."""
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
    """golden-5: on `refund_confirmed`, the confirmation object (schema_valid
    check) is built directly from tool_caller's mock confirmation — the
    executor doesn't re-derive or reshape it, just surfaces it as-is so the
    schema check is validating the actual upstream data, not an executor
    reformatting of it. Any other critic decision (mismatch / error /
    unable_to_evaluate) yields no confirmation object and an explanatory
    message instead, per CT-1.1.9's schema-mismatch scenario."""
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


def build_response(
    query_type: str,
    decision: Optional[str],
    reasoning: Optional[str],
    order_id: Optional[str],
    tool_result: Optional[dict],
    tool_error: Optional[str],
    policy_text: Optional[str],
) -> tuple[str, Optional[dict]]:
    """Core dispatch, by query_type (mirrors planner.py's QueryType values
    and critic.py's evaluate() dispatch so golden/failure test cases can
    drive this directly). Returns (response_text, confirmation)."""
    if query_type == "order_status":
        return _render_order_status(tool_result, tool_error), None

    if query_type == "policy_question":
        return _render_policy_question(policy_text), None

    if query_type == "return_eligibility":
        return _render_return_eligibility(decision or "unable_to_evaluate", reasoning or ""), None

    if query_type == "refund":
        return _render_refund(decision or "unable_to_evaluate", reasoning or "", tool_result)

    # unknown / unhandled query_type — no rubric, no rendering rule for v1;
    # be transparent about that rather than fabricating a plausible answer.
    return (
        "Sorry, we weren't able to help with that request — a support "
        "agent will follow up.",
        None,
    )


def executor_agent(input_data: dict) -> dict:
    """Agent-call interface expected by the (future) instrumentation wrapper
    (CT-1.2.1): plain dict in, plain dict out, so a decorator/context-manager
    can capture `input`/`output` verbatim per CausalTrace_Data_Model.md §5.

    Expected `input_data` shape (the orchestrator, CT-1.1.6, assembles this
    from planner/retriever/tool_caller/critic outputs per the pipeline flow
    in CausalTrace_System_Architecture.md §2):
        {
          "query_type": "...",          # from planner
          "order_id": "...",            # from planner
          "raw_query": "...",           # from planner
          "decision": "...",            # from critic
          "reasoning": "...",           # from critic
          "tool_result": {...} | None,  # tool_caller's "result" field
          "tool_error": "..." | None,   # tool_caller's "error" field
          "policy_text": "..." | None,  # retriever's "policy_text" field
        }

    No failure-injection override hooks live here on purpose: the executor
    is a pure pass-through renderer of whatever upstream produced, so
    CT-1.1.8–CT-1.1.11 all corrupt an earlier node and this agent just
    faithfully (and, per that corruption, incorrectly) reports the result —
    which is exactly what lets the causal engine's blame scoring point back
    at the actual corrupted node instead of the executor.
    """
    query_type = input_data.get("query_type", "unknown")
    decision = input_data.get("decision")
    reasoning = input_data.get("reasoning")
    order_id = input_data.get("order_id")
    raw_query = input_data.get("raw_query", "")
    tool_result = input_data.get("tool_result")
    tool_error = input_data.get("tool_error")
    policy_text = input_data.get("policy_text")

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
    return result.to_dict()


if __name__ == "__main__":
    import json

    from critic import critic_agent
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
        critic_out = critic_agent(
            {
                **planner_out,
                "policy_id": retriever_out["policy_id"] if retriever_out else None,
                "category": retriever_out["category"] if retriever_out else None,
                "tool_result": tool_out["result"] if tool_out else None,
                "tool_error": tool_out["error"] if tool_out else None,
            }
        )
        executor_out = executor_agent(
            {
                **planner_out,
                "decision": critic_out["decision"],
                "reasoning": critic_out["reasoning"],
                "tool_result": tool_out["result"] if tool_out else None,
                "tool_error": tool_out["error"] if tool_out else None,
                "policy_text": retriever_out["policy_text"] if retriever_out else None,
            }
        )
        print(json.dumps({"query": query, "final_output": executor_out}, indent=2))

    for q in [
        "Where's my order #1042?",  # golden-1
        "Can I return order #1042, a blender bought 10 days ago?",  # golden-2
        "Can I return order #1055, headphones bought 20 days ago?",  # golden-3
        "What's your return policy on gift cards?",  # golden-4
        "Refund order #1042, I already confirmed eligibility.",  # golden-5
    ]:
        run_golden(q)

    # CT-1.1.11 — context truncation: order_date/status truncated from
    # critic's input upstream, critic defaults to "not_eligible" even
    # though golden-2's blender (10 days) should be eligible. Executor
    # faithfully renders the (incorrect) critic decision — the wrong final
    # output traces back to critic.py, not to this agent.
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
    truncated_executor_out = executor_agent(
        {
            **planner_out,
            "decision": truncated_critic_out["decision"],
            "reasoning": truncated_critic_out["reasoning"],
            "tool_result": tool_out["result"],
            "tool_error": tool_out["error"],
            "policy_text": "Most items may be returned within 30 days of purchase for a full refund.",
        }
    )
    print(
        json.dumps(
            {"scenario": "injected-context-truncation-1", "final_output": truncated_executor_out},
            indent=2,
        )
    )
