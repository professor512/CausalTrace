"""
Executor agent — CausalTrace toy pipeline (CT-1.1.5, extended by CT-1.6.4)

Role (per CausalTrace_Toy_Pipeline_Test_Cases.md §1):
    Produces the final customer-facing response. Sits at the end of the
    pipeline (planner -> retriever -> tool_caller -> critic -> executor)
    and turns the critic's decision (plus whatever upstream context is
    relevant) into the text/object the customer actually sees.

CT-1.1.5 baseline behavior is fully deterministic — no LLM call required,
so the toy pipeline stays runnable end-to-end without a provider/API key
decision. That baseline is preserved unchanged as the default (llm_client
omitted / None).

CT-1.6.4 adds an OPTIONAL LLM-backed rephrasing path, scoped narrowly:
    - `order_status` and `policy_question` only. Both are `contains_keyword`
      checks (CausalTrace_Toy_Pipeline_Test_Cases.md §2, golden-1/golden-4),
      so a rephrased sentence can still satisfy the test as long as the
      required literal facts survive the rewrite.
    - `return_eligibility` and `refund` are explicitly EXCLUDED from the
      LLM path. golden-2/golden-3 are `exact_match` against one of two
      fixed strings, and golden-5 is `schema_valid` against the refund
      confirmation object — free-text rephrasing has no business anywhere
      near those checks, so those two branches stay 100% templated
      regardless of whether an llm_client is supplied.
    - The LLM's only job is to reword already-computed facts into more
      natural language — it never decides eligibility, status, or policy
      content. This mirrors the same "LLM rephrases, code decides" split
      used in `critic.py`'s `llm_phrase_reasoning` (CT-1.6.3) and is the
      executor-level embodiment of scope-doc principle 4 ("explanations
      must be grounded, never invented") applied one layer earlier.
    - Guardrail: the rewritten text is validated to still contain the
      required literal facts (order id + status for order_status;
      category-specific keywords for policy_question) before being
      trusted. On validation failure OR any LLM exception, this falls back
      to the exact same deterministic templated text CT-1.1.5 always
      produced — same fail-safe contract as `retriever.llm_based_retrieve`
      (hard validation against known-good values) and
      `critic.llm_phrase_reasoning` (fallback to the original text).

Design notes tying this to other project docs:
    - Output shape matches EXECUTOR_OUTPUT_SCHEMA, which is what gets
      captured as this node's `expected_output_schema` in the data model
      (CausalTrace_Data_Model.md §5) once instrumentation (CT-1.2.*) wraps
      this function. The schema is unchanged by CT-1.6.4 — `response_text`
      is still just a string, regardless of which path produced it.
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
      actual corrupted node rather than to executor-side guessing. The
      CT-1.6.4 LLM path preserves this property by construction: it only
      ever rephrases facts the templated path would already have used, and
      the guardrail refuses to trust a rewrite that drops those facts.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Any, Optional


AGENT_ROLE = "executor"


# --------------------------------------------------------------------------
# Fixed customer-facing strings. golden-2/golden-3 (and the CT-1.1.10/
# CT-1.1.11 scenarios that corrupt their upstream nodes) are `exact_match`
# checks against these two strings verbatim
# (CausalTrace_Toy_Pipeline_Test_Cases.md §2) — keep them as named
# constants so nothing downstream can accidentally drift from the doc.
# These are NEVER touched by the CT-1.6.4 LLM path.
# --------------------------------------------------------------------------
_ELIGIBLE_TEXT = "Yes, eligible for return"
_NOT_ELIGIBLE_TEXT = "No, outside the return window"


# --------------------------------------------------------------------------
# Output schema — captured as Node.expected_output_schema at instrumentation
# time (CausalTrace_System_Architecture.md §3). `confirmation` is populated
# only for successful refunds; every other query_type leaves it null and
# relies on `response_text` instead. Unchanged by CT-1.6.4.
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
    the keyword check has something literal to find. This is also the
    fallback the CT-1.6.4 LLM path degrades to."""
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
    inventing policy text. This is also the fallback the CT-1.6.4 LLM
    path degrades to."""
    if policy_text:
        return policy_text
    return "We don't have policy details for that right now — please contact support."


def _render_return_eligibility(decision: str, reasoning: str) -> str:
    """golden-2/golden-3 and their CT-1.1.10/CT-1.1.11 failure-injected
    counterparts: exact_match against one of the two fixed strings above
    when the critic reached a real eligible/not_eligible verdict. If the
    critic couldn't evaluate at all (`unable_to_evaluate`), surface its
    reasoning instead of forcing a fixed string that would misrepresent
    what actually happened.

    Deliberately has NO llm_client parameter — CT-1.6.4 explicitly
    excludes this branch from the LLM path (exact_match dependency)."""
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
    message instead, per CT-1.1.9's schema-mismatch scenario.

    Deliberately has NO llm_client parameter — CT-1.6.4 explicitly
    excludes this branch from the LLM path (schema_valid dependency on
    `confirmation`, and no test asserts response_text wording here)."""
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


# ==========================================================================
# CT-1.6.4 — optional LLM-backed rephrasing (order_status / policy_question
# only). Mirrors the `_llm_based_*_impl` / public / `*_with_usage` split
# used throughout planner.py / retriever.py / critic.py.
# ==========================================================================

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

# Category-specific keywords a rewritten policy_question response must
# retain to be trusted (CT-1.6.4 guardrail). Keyed on the retriever's
# `category` field (see agents/retriever.py's POLICY_CORPUS). An unknown/
# missing category requires no extra keywords beyond the base non-empty/
# length check — conservative default rather than silently accepting
# anything.
_POLICY_REQUIRED_KEYWORDS: dict[str, tuple[str, ...]] = {
    "gift_card": ("gift card", "non-returnable"),
    "electronics": ("14",),
    "standard": ("30",),
}

_MAX_REWRITE_LENGTH = 400  # degenerate-response guard, mirrors critic.py


def _validate_order_status_text(text: str, tool_result: dict) -> bool:
    """Hard guardrail for the order_status rewrite: the order id and
    status must survive verbatim, or the rewrite is untrustworthy (this
    is exactly what golden-1's `contains_keyword` check requires, so
    failing this locally means we'd fail that test too — better to catch
    it here and fall back than to ship a broken rewrite)."""
    if not text or len(text) > _MAX_REWRITE_LENGTH:
        return False
    order_id = str(tool_result.get("order_id", ""))
    status = str(tool_result.get("status", ""))
    if not order_id or not status:
        return False
    return order_id in text and status.lower() in text.lower()


def _validate_policy_question_text(text: str, category: Optional[str]) -> bool:
    """Hard guardrail for the policy_question rewrite: category-specific
    facts (e.g. "gift card" + "non-returnable", or the day-count window)
    must survive the rewrite. Unknown category falls back to a bare
    sanity check (non-empty, not implausibly long) rather than requiring
    keywords we have no basis for."""
    if not text or len(text) > _MAX_REWRITE_LENGTH:
        return False
    required = _POLICY_REQUIRED_KEYWORDS.get(category or "", ())
    lowered = text.lower()
    return all(kw.lower() in lowered for kw in required)


def _llm_render_order_status_impl(
    tool_result: Optional[dict], tool_error: Optional[str], llm_client
) -> tuple[str, Optional[Any]]:
    """Shared implementation behind `llm_render_order_status` and
    `llm_render_order_status_with_usage`. Returns `(text, raw_response)`;
    `raw_response` is `None` whenever the templated fallback was used
    (nothing to rephrase, validation failure, or any exception)."""
    if not tool_result:
        # Nothing to rephrase — no order was found. Stay deterministic;
        # there's no fact-set for the LLM to work from here, and the
        # templated "couldn't find that order" message is already the
        # right answer.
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
    except Exception as exc:  # noqa: BLE001 — any LLM failure mode
        # (network, empty/degenerate response, dropped facts) degrades to
        # the deterministic templated response rather than crashing the
        # pipeline run or shipping an unvalidated rewrite.
        warnings.warn(
            f"llm_render_order_status failed ({exc!r}); falling back to templated response.",
            RuntimeWarning,
        )
        return _render_order_status(tool_result, tool_error), None


def llm_render_order_status(
    tool_result: Optional[dict], tool_error: Optional[str], llm_client
) -> str:
    """Rephrase the order_status response via the CT-0.2.8 Gemini client.
    Same `llm_client` contract as `planner.llm_based_plan` /
    `retriever.llm_based_retrieve` / `critic.llm_phrase_reasoning`.

    Public contract: returns only the rewritten (or, on failure/validation
    miss, templated) text. Callers that also need token usage / model name
    for instrumentation should use `llm_render_order_status_with_usage`.
    """
    text, _response = _llm_render_order_status_impl(tool_result, tool_error, llm_client)
    return text


def llm_render_order_status_with_usage(
    tool_result: Optional[dict], tool_error: Optional[str], llm_client
) -> tuple[str, Optional[dict], Optional[str]]:
    """Same behavior as `llm_render_order_status`, but also returns
    `(token_usage, model_used)` for instrumentation (CT-1.2.2), mirroring
    `critic.llm_phrase_reasoning_with_usage`."""
    model_name = _resolve_model_name()
    text, response = _llm_render_order_status_impl(tool_result, tool_error, llm_client)
    token_usage = _extract_token_usage(response) if response is not None else None
    return text, token_usage, model_name


def _llm_render_policy_question_impl(
    policy_text: Optional[str], category: Optional[str], llm_client
) -> tuple[str, Optional[Any]]:
    """Shared implementation behind `llm_render_policy_question` and
    `llm_render_policy_question_with_usage`."""
    if not policy_text:
        # Nothing to rephrase — retrieval didn't run / found nothing.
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
    except Exception as exc:  # noqa: BLE001 — see llm_render_order_status
        warnings.warn(
            f"llm_render_policy_question failed ({exc!r}); falling back to templated response.",
            RuntimeWarning,
        )
        return _render_policy_question(policy_text), None


def llm_render_policy_question(
    policy_text: Optional[str], category: Optional[str], llm_client
) -> str:
    """Rephrase the policy_question response via the CT-0.2.8 Gemini
    client. Public contract: returns only the rewritten (or fallback)
    text — use `llm_render_policy_question_with_usage` for instrumentation
    data."""
    text, _response = _llm_render_policy_question_impl(policy_text, category, llm_client)
    return text


def llm_render_policy_question_with_usage(
    policy_text: Optional[str], category: Optional[str], llm_client
) -> tuple[str, Optional[dict], Optional[str]]:
    """Same behavior as `llm_render_policy_question`, but also returns
    `(token_usage, model_used)` for instrumentation (CT-1.2.2)."""
    model_name = _resolve_model_name()
    text, response = _llm_render_policy_question_impl(policy_text, category, llm_client)
    token_usage = _extract_token_usage(response) if response is not None else None
    return text, token_usage, model_name


def _extract_token_usage(response) -> Optional[dict]:
    """Identical shape/behavior to `planner._extract_token_usage` /
    `retriever._extract_token_usage` / `critic._extract_token_usage` —
    duplicated rather than imported to keep `executor.py` independently
    importable (architecture doc §9.1: no layer imports another layer's
    internals, applied between sibling agents too)."""
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return None
    return {
        "prompt_tokens": getattr(usage, "prompt_token_count", None),
        "completion_tokens": getattr(usage, "candidates_token_count", None),
        "total_tokens": getattr(usage, "total_token_count", None),
    }


def _resolve_model_name() -> str:
    """Same fallback-import pattern as the other agents' `_resolve_model_name`."""
    try:
        from api.config.llm_client import COUNTERFACTUAL_MODEL

        return COUNTERFACTUAL_MODEL
    except Exception:
        return "gemini-3.5-flash-lite"  # must match api/config/llm_client.py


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
    """Core dispatch, by query_type (mirrors planner.py's QueryType values
    and critic.py's evaluate() dispatch so golden/failure test cases can
    drive this directly). Returns (response_text, confirmation).

    `llm_client` (CT-1.6.4): optional. When supplied, ONLY the
    `order_status` and `policy_question` branches attempt an LLM
    rephrasing (with a guardrail + deterministic fallback — see
    `llm_render_order_status` / `llm_render_policy_question` above).
    `return_eligibility` and `refund` never look at `llm_client` at all —
    passing one has no effect on those branches, by design.

    `category` (CT-1.6.4): optional, only consulted by the
    policy_question LLM guardrail to pick which keywords the rewrite must
    retain. Ignored everywhere else.
    """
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

    # unknown / unhandled query_type — no rubric, no rendering rule for v1;
    # be transparent about that rather than fabricating a plausible answer.
    return (
        "Sorry, we weren't able to help with that request — a support "
        "agent will follow up.",
        None,
    )


def executor_agent(input_data: dict, llm_client=None) -> dict:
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
          "category": "..." | None,     # retriever's "category" field
                                         # (CT-1.6.4, only consulted by the
                                         # policy_question LLM guardrail)
        }

    `llm_client` (CT-1.6.4): optional, mirrors `planner_agent` /
    `retriever_agent` / `critic_agent`'s parameter. `None` (default) keeps
    this 100% deterministic/templated, matching every existing golden/
    injected test's expectations. When supplied, only order_status/
    policy_question responses may be rephrased — see `build_response`.

    No failure-injection override hooks live here on purpose: the executor
    is a pure pass-through renderer of whatever upstream produced, so
    CT-1.1.8–CT-1.1.11 all corrupt an earlier node and this agent just
    faithfully (and, per that corruption, incorrectly) reports the result —
    which is exactly what lets the causal engine's blame scoring point back
    at the actual corrupted node instead of the executor. CT-1.6.4's LLM
    path preserves this: it can only reword facts it was handed, never
    invent or correct them.
    """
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
    """CT-1.6.4's pipeline-facing entry point — same output as
    `executor_agent`, but also returns `(token_usage, model_used)` so
    `pipeline.py`'s `Step` can capture real instrumentation data, without
    changing `executor_agent`'s plain-dict-out contract that every
    existing call site (including every current test) depends on. Mirrors
    `critic.critic_agent_with_usage`.

    `token_usage`/`model_used` are `None` whenever no LLM call was
    attempted at all — no `llm_client`, a query_type outside
    order_status/policy_question, or a fallback to the templated path
    (nothing was billed on a fallback, same convention as every other
    agent's `*_with_usage` function).
    """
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
                "category": retriever_out["category"] if retriever_out else None,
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
            "category": "standard",
        }
    )
    print(
        json.dumps(
            {"scenario": "injected-context-truncation-1", "final_output": truncated_executor_out},
            indent=2,
        )
    )
