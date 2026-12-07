"""
LLM corrected-output generation — CausalTrace causal engine (CT-2.1.2)

`LLMCorrector` implements the `Corrector` interface (CT-2.1.1): given one
recorded node, ask an LLM what a *correct* agent in that role would have
output for that node's input, constrained to the node's recorded
`expected_output_schema`.

How "constrained to the schema" is enforced (not trusted to the model):
  1. The schema is in the prompt, and the call requests JSON
     (`response_mime_type="application/json"`, same convention as the
     agents' own LLM paths).
  2. Role-specific *grounding* overwrites fields the LLM must not invent:
       - every role: `raw_query` is pinned to the node input's query
       - retriever: `category` / `policy_text` come from POLICY_CORPUS for
         the chosen `policy_id` (an unknown id is rejected)
       - tool_caller: `result` / `error` are produced by executing the
         chosen tool on the corrected args *in the replay sandbox*
         (CT-2.2.2) — the LLM picks the call, it never fabricates the
         tool's response, and the call never reaches a live tool
  3. The grounded output is validated with jsonschema. On a parse or
     validation failure the error is fed back and the call retried, up to
     `max_attempts`. Still invalid -> `CorrectionError`; an unvalidated
     output is never returned.

What the LLM is shown — and deliberately NOT shown:
  - shown: the role's spec, the node's input, its original output, the
    schema, and the fact that the pipeline's final answer was judged wrong
  - not shown: fault-injection hooks (`force_*`, `truncate_fields`) — they
    are test-harness artifacts a real agent's input wouldn't contain — and
    never the test case's expected answer / correctness spec (that would
    make every intervention trivially "succeed").
  The model is told to correct the node *given its input*, and to return
  the original unchanged if it is already right. That is what keeps blame
  on the root-cause node: a downstream node that faithfully processed a
  bad upstream value is not "fixed" into the right answer.
"""
from __future__ import annotations

import json
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from causal_engine.intervention import (  # noqa: E402
    CorrectionError,
    Intervention,
    TraceLike,
    _make,
    strip_injection_hooks,
    validate_output,
)
from causal_engine.sandbox import ReplaySandbox, UnregisteredToolError  # noqa: E402

DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_MAX_RATE_LIMIT_WAITS = 5
DEFAULT_RATE_LIMIT_WAIT_S = 30.0
_RETRY_IN = re.compile(r"retry in ([0-9.]+)\s*s", re.IGNORECASE)
_RETRY_DELAY = re.compile(r"retryDelay['\"]?\s*:\s*['\"]?([0-9.]+)s")


def rate_limit_delay(exc: BaseException) -> Optional[float]:
    """Seconds to wait if `exc` is a provider rate-limit error (HTTP 429 /
    RESOURCE_EXHAUSTED), using the server's own retry hint when present;
    None for any other error."""
    text = str(exc)
    if "429" not in text and "RESOURCE_EXHAUSTED" not in text:
        return None
    m = _RETRY_IN.search(text) or _RETRY_DELAY.search(text)
    return float(m.group(1)) if m else DEFAULT_RATE_LIMIT_WAIT_S


def _short(exc: BaseException, limit: int = 200) -> str:
    from causal_engine.llm_resilience import redact  # CT-4.5.3: never store a key

    text = redact(repr(exc))
    return text if len(text) <= limit else text[:limit] + "..."


def _resolve_model_name() -> str:
    # Same pattern as the agents: importing api.config.llm_client raises if
    # GEMINI_API_KEY is unset, which must not break offline/fake-client use.
    try:
        from api.config.llm_client import COUNTERFACTUAL_MODEL

        return COUNTERFACTUAL_MODEL
    except Exception:  # noqa: BLE001
        return "gemini-3.5-flash-lite"


# ---------------------------------------------------------------------
# Role specs: what a correct agent in each role does. This is the agent's
# contract (the same facts the rule-based agents encode), not the answer.
# ---------------------------------------------------------------------
def _role_spec(role: str) -> str:
    if role == "planner":
        return (
            "Classify the customer query. query_type is one of order_status, "
            "return_eligibility, policy_question, refund, unknown. "
            "order_status/refund need an order lookup only; return_eligibility needs "
            "both an order lookup and a policy lookup; policy_question needs a policy "
            "lookup only. order_id is the referenced order number (digits only) or null."
        )
    if role == "retriever":
        from retriever import POLICY_CORPUS

        docs = "\n".join(f'  - "{d.policy_id}": {d.text}' for d in POLICY_CORPUS)
        return (
            "Pick the ONE return/refund policy that applies to the item in the query. "
            "The most specific policy wins; standard_30_day applies only when nothing "
            f"more specific does. Available policies:\n{docs}\n"
            "category and policy_text are filled in from the chosen policy automatically."
        )
    if role == "tool_caller":
        return (
            "Call exactly one mock tool for the order the planner identified:\n"
            "  - get_order_status(order_id: string) for order_status / return_eligibility\n"
            "  - issue_refund(order_id: string, amount: number) for refund; amount is the "
            "order's order_total (from the order record you read, shown below) as a plain number\n"
            "Use the order_id from your input — never a different one. result and error "
            "are filled in by actually executing the call; you may leave them null."
        )
    if role == "critic":
        from critic import _RETURN_WINDOW_DAYS
        from tool_caller import FIXTURE_TODAY

        return (
            f"Apply the business rubric. Today's date is {FIXTURE_TODAY}. Return windows "
            f"by policy category (days): {_RETURN_WINDOW_DAYS} (gift_card = non-returnable). "
            "The window to apply is the one for the policy `category` IN YOUR INPUT, even if "
            "the item seems to belong to another category: choosing the policy is the "
            "retriever's job, not yours (CT-4.4.1). "
            "return_eligibility: days_since_order = today - order_date; eligible iff "
            "days_since_order <= window. refund: refund_confirmed iff the tool returned a "
            "numeric refund_amount equal to the order total, else refund_mismatch. "
            "order_status / policy_question: decision is pass_through."
        )
    if role == "executor":
        from executor import _ELIGIBLE_TEXT, _NOT_ELIGIBLE_TEXT

        return (
            "Write the customer-facing reply from the critic's decision and the tool / "
            "policy facts. For return_eligibility the response_text must be exactly "
            f'"{_ELIGIBLE_TEXT}" (decision eligible) or "{_NOT_ELIGIBLE_TEXT}" '
            "(decision not_eligible). For a refund_confirmed decision, confirmation copies "
            "order_id, refund_amount, confirmation_id, status from the tool result; "
            "otherwise confirmation is null. Do not invent facts. If your input lacks what "
            "the reply needs (no decision, no tool result, an unknown query type), reply as "
            "the pipeline does when it cannot help; never answer the customer's question "
            "yourself from the query text."
        )
    return "Produce the output a correct agent in this role would produce."


_PROMPT = """You are a debugging assistant for a multi-agent customer-support pipeline \
(planner -> retriever -> tool_caller -> critic -> executor). The pipeline's final answer \
for the query below was judged INCORRECT. You are examining ONE agent: the {role}. \
This agent may or may not be responsible.

Your job: output what a CORRECT {role} would have produced GIVEN THE INPUT IT RECEIVED. \
Fix only this agent's own mistakes; do not compensate for errors in its input. Use only \
facts present in its input (and in the data it reads, if shown below); never fill a gap \
with your own knowledge of the item, the policy or the business. If the original output \
is already correct for this input, return it unchanged.

Role specification:
{spec}

Customer query: {query}

Agent input (JSON):
{input}
{reads}
Agent's original output (JSON):
{output}

The output MUST be a single JSON object valid against this JSON Schema:
{schema}

Respond with ONLY the JSON object. No prose, no markdown fences."""

_RETRY_SUFFIX = """

Your previous answer was rejected: {error}
Return a corrected JSON object that fixes this."""


# ---------------------------------------------------------------------
# Grounding
# ---------------------------------------------------------------------
def execute_mock_tool(tool_name: str, args: dict) -> tuple[Optional[dict], Optional[str]]:
    """Answer one tool call in a fresh replay sandbox; returns (result, error).

    Simulator only (no recordings) and never a live tool (CT-2.2.2).
    `LLMCorrector.correct` uses a sandbox seeded from the trace instead.
    """
    sandbox = ReplaySandbox()
    with sandbox.active():
        return sandbox.execute_safe(tool_name, args)


def _query_of(node_input: dict) -> str:
    return node_input.get("raw_query") or node_input.get("query") or ""


def ground_output(
    role: str,
    proposed: dict,
    node_input: dict,
    tool_executor: Callable[[str, dict], tuple] = execute_mock_tool,
) -> dict:
    """Overwrite fields the LLM must not invent. Raises CorrectionError on
    a choice outside the node's fixed vocabulary."""
    out = dict(proposed)
    query = _query_of(node_input)
    out["raw_query"] = query  # every role's schema carries raw_query; never LLM-authored

    if role == "retriever":
        from retriever import POLICY_CORPUS

        by_id = {d.policy_id: d for d in POLICY_CORPUS}
        doc = by_id.get(out.get("policy_id"))
        if doc is None:
            raise CorrectionError(
                f"unknown policy_id {out.get('policy_id')!r}; must be one of {sorted(by_id)}"
            )
        out["category"] = doc.category
        out["policy_text"] = doc.text
        out.setdefault("matched_keywords", [])
        out.setdefault("match_score", 1.0)

    elif role == "tool_caller":
        args = out.get("args")
        if not isinstance(args, dict):
            raise CorrectionError("tool_caller output needs an 'args' object")
        try:
            out["result"], out["error"] = tool_executor(out.get("tool_name"), args)
        except UnregisteredToolError as exc:  # LLM named a tool that doesn't exist: retryable
            raise CorrectionError(f"unknown tool_name {out.get('tool_name')!r}: {exc}") from exc

    return out


# ---------------------------------------------------------------------
# The corrector
# ---------------------------------------------------------------------
def _usage(response) -> Optional[dict]:
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return None
    return {
        "prompt_tokens": getattr(usage, "prompt_token_count", None) or 0,
        "completion_tokens": getattr(usage, "candidates_token_count", None) or 0,
        "total_tokens": getattr(usage, "total_token_count", None) or 0,
    }


def _add_usage(total: Optional[dict], new: Optional[dict]) -> Optional[dict]:
    if new is None:
        return total
    if total is None:
        return dict(new)
    return {k: total.get(k, 0) + new.get(k, 0) for k in set(total) | set(new)}


def _strip_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        if t.rstrip().endswith("```"):
            t = t.rstrip()[:-3]
    return t.strip()


PROMPT_VERSION = "corrector-v3"  # v2 (CT-4.4.1): read-only data access, no-compensation rules;
# v3 (CT-4.5.4): the critic's refund check gets the order record too


def read_only_context(role: str, node_input: dict) -> Optional[dict]:
    """Data the agent itself reads while working, repeated read-only (CT-4.4.1).

    A correct output can depend on state the agent reads but does not record
    in its input: the tool caller looks up the order record (the refund
    amount is its `order_total`). A corrector that sees only the input must
    guess such values. Here the same read is done again, with no side
    effects, for the id the agent was given by its upstream input, never
    for anything taken from the faulty output, so it reveals nothing about
    the fault.

    Which agents read what (agents/*.py): the tool caller reads the order
    record for every call; the critic reads it for a refund (it checks the
    refunded amount against `order_total`, agents/critic.py).
    """
    if role == "critic" and (node_input or {}).get("query_type") != "refund":
        return None
    if role not in ("tool_caller", "critic"):
        return None
    from tool_caller import OrderNotFoundError, lookup_order

    order_id = (node_input or {}).get("order_id")
    if order_id is None:
        return None
    try:
        return {"order_record": dict(lookup_order(order_id))}
    except OrderNotFoundError as exc:
        return {"order_record": None, "lookup_error": str(exc)}


_READS = """
Data this agent reads while working (looked up again now, read-only, for the order id in \
its input):
{data}
"""


def build_prompt(node: dict) -> str:
    role = node["agent_role"]
    shown_input = strip_injection_hooks(node["input"])
    reads = read_only_context(role, node["input"])
    return _PROMPT.format(
        role=role,
        spec=_role_spec(role),
        query=_query_of(node["input"]),
        input=json.dumps(shown_input, indent=2, sort_keys=True),
        reads=_READS.format(data=json.dumps(reads, indent=2, sort_keys=True, default=str)) if reads else "",
        output=json.dumps(node["output"], indent=2, sort_keys=True),
        schema=json.dumps(node.get("expected_output_schema") or {}, indent=2),
    )


@dataclass
class LLMCorrector:
    """Schema-constrained, grounded LLM corrector.

    `llm_client` is a google-genai `Client` (or any object exposing
    `.models.generate_content(model=, contents=, config=)` returning an
    object with `.text`) — tests pass a fake.

    Rate limits: a 429 / RESOURCE_EXHAUSTED error does not use up one of
    `max_attempts`. The corrector sleeps for the server's retry hint and
    tries again, up to `max_rate_limit_waits` times per correction.
    `min_interval_s` additionally paces calls from this corrector instance
    (e.g. 60/14 for a 15-requests-per-minute free tier), so limits are
    rarely hit in the first place.
    """

    llm_client: Any
    model: Optional[str] = None
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    # None (default): a ReplaySandbox seeded from the trace being corrected.
    tool_executor: Optional[Callable[[str, dict], tuple]] = None
    min_interval_s: float = 0.0
    max_rate_limit_waits: int = DEFAULT_MAX_RATE_LIMIT_WAITS
    sleep: Callable[[float], None] = field(default=time.sleep, repr=False)
    clock: Callable[[], float] = field(default=time.monotonic, repr=False)
    strategy: str = field(default="llm", init=False)
    rate_limit_waits: int = field(default=0, init=False)  # total, for reporting
    _last_call: Optional[float] = field(default=None, init=False, repr=False)

    def _pace(self) -> None:
        if self.min_interval_s > 0 and self._last_call is not None:
            remaining = self.min_interval_s - (self.clock() - self._last_call)
            if remaining > 0:
                self.sleep(remaining)
        self._last_call = self.clock()

    def correct(self, node: dict, trace: TraceLike = None) -> Intervention:
        if self.llm_client is None:
            raise CorrectionError("LLMCorrector needs an llm_client")
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")

        model = self.model or _resolve_model_name()
        role = node["agent_role"]
        schema = node.get("expected_output_schema")
        base_prompt = build_prompt(node)
        prompt = base_prompt
        usage: Optional[dict] = None
        errors: list[str] = []
        sandbox = ReplaySandbox.from_trace(trace)
        tool_executor = self.tool_executor or sandbox.execute_safe

        attempt, waits = 0, 0
        while attempt < self.max_attempts:
            attempt += 1
            self._pace()
            try:
                response = self.llm_client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config={"response_mime_type": "application/json"},
                )
            except Exception as exc:  # noqa: BLE001 — provider errors count as a failed attempt
                delay = rate_limit_delay(exc)
                if delay is not None and waits < self.max_rate_limit_waits:
                    waits += 1
                    self.rate_limit_waits += 1
                    attempt -= 1  # a rate limit is not the model's fault: retry the same attempt
                    self.sleep(delay + 1.0)
                    continue
                errors.append(f"attempt {attempt}: LLM call failed: {_short(exc)}")
                continue
            usage = _add_usage(usage, _usage(response))

            try:
                proposed = json.loads(_strip_fences(response.text or ""))
                if not isinstance(proposed, dict):
                    raise CorrectionError("response is not a JSON object")
                with sandbox.active():
                    grounded = ground_output(role, proposed, node["input"], tool_executor)
                validate_output(grounded, schema)
            except (ValueError, CorrectionError) as exc:  # JSONDecodeError is a ValueError
                errors.append(f"attempt {attempt}: {exc}")
                prompt = base_prompt + _RETRY_SUFFIX.format(error=exc)
                continue

            notes = "; ".join(errors) if errors else ""
            return _make(
                node, grounded, self.strategy, model,
                token_usage=usage, attempts=attempt, notes=notes,
            )

        raise CorrectionError(
            f"LLMCorrector could not produce a schema-valid {role} output after "
            f"{self.max_attempts} attempt(s): " + " | ".join(errors)
        )
