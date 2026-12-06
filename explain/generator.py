"""
Explanation generator — CausalTrace (CT-3.2.2)

    facts = build_facts(report_dict)
    exp = LLMExplainer(llm_client).explain(facts)      # Gemini, guarded
    exp = template_explanation(facts)                  # deterministic, offline
    exp.text, exp.claims, exp.referenced_fields, exp.guardrail

Two generators, one output shape (`Explanation`):

  llm       `LLMExplainer`: one call to the explanation-tier model
            (api/config/llm_client.EXPLANATION_MODEL, JSON mode) per attempt.
            The reply is parsed and checked by explain.guardrails; on a
            format error or any violation the violations are fed back and
            the call retried, up to `max_attempts`. Temporary provider errors
            wait and do not use up an attempt: rate limits (429) for the
            server's hint, overload (503 "high demand") with backoff
            (`transient_delay`). If every attempt fails, the result is the
            template explanation with `guardrail.fallback_reason` set and the
            rejected attempts' violations kept, unless `fallback=False`, in
            which case ExplanationError is raised. An explanation that failed
            the guardrails is never returned.
  template  `template_explanation`: fixed sentences filled from the facts,
            one per verdict shape. Needs no API key, is always grounded
            (tests run every scenario through the guardrails), and is the
            fallback above.

`llm_client` is a google-genai `Client` or anything exposing
`.models.generate_content(model=, contents=, config=)` returning an object
with `.text` (tests pass fakes).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

from causal_engine.llm_corrector import _add_usage, _short, _usage, rate_limit_delay
from classifier.taxonomy import TAXONOMY
from explain.facts import ROLES, build_facts
from explain.guardrails import ResponseFormatError, check_claims, parse_response
from explain.prompt import PROMPT_VERSION, build_prompt, retry_prompt

GENERATORS = ("llm", "template")
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_MAX_RATE_LIMIT_WAITS = 5
OVERLOAD_BACKOFF_S = (5.0, 10.0, 20.0, 40.0, 60.0)  # waits for 503 / overloaded, in order
_OVERLOADED = ("503", "UNAVAILABLE", "overloaded", "high demand")


def transient_delay(exc: BaseException, waits_so_far: int) -> Optional[float]:
    """Seconds to wait before retrying a *temporary* provider error, else None.

    429 / RESOURCE_EXHAUSTED: the server's retry hint (rate_limit_delay).
    503 / UNAVAILABLE / "high demand": the model is overloaded; back off
    5, 10, 20, 40, 60 s. Neither is the model's fault, so neither uses up an
    attempt; both are capped by max_rate_limit_waits."""
    delay = rate_limit_delay(exc)
    if delay is not None:
        return delay
    text = str(exc)
    if any(marker in text for marker in _OVERLOADED):
        return OVERLOAD_BACKOFF_S[min(waits_so_far, len(OVERLOAD_BACKOFF_S) - 1)]
    return None


class ExplanationError(RuntimeError):
    """No grounded explanation could be produced (only with fallback=False)."""


@dataclass
class Explanation:
    text: str
    claims: list                 # [{"text": str, "fields": [fact id, ...]}]
    referenced_fields: list      # union of every claim's fields, in first-cited order
    generator: str               # "llm" | "template"
    model_used: Optional[str]
    prompt_version: str
    guardrail: dict              # passed, attempts, violations, fallback_reason
    facts: dict
    token_usage: Optional[dict] = None

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


def _referenced(claims: list) -> list:
    return list(dict.fromkeys(f for c in claims for f in c["fields"]))


def _make(claims: list, facts: Mapping, generator: str, model: Optional[str], guardrail: dict,
          token_usage: Optional[dict] = None) -> Explanation:
    return Explanation(
        text=" ".join(c["text"] for c in claims), claims=claims, referenced_fields=_referenced(claims),
        generator=generator, model_used=model, prompt_version=PROMPT_VERSION, guardrail=guardrail,
        facts=dict(facts), token_usage=token_usage,
    )


# ---------------------------------------------------------------------
# template
# ---------------------------------------------------------------------
def role_name(role: str) -> str:
    return role.replace("_", " ")


def _pct(v) -> str:
    return f"{100.0 * float(v or 0.0):.0f}%"


def _join(items: list) -> str:
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _the(roles) -> str:
    return _join([f"the {role_name(r)}" for r in roles])


def _type_clause(facts: Mapping, role: str) -> Optional[tuple[str, list]]:
    t = facts.get(f"nodes.{role}.predicted_failure_type")
    if not t:
        return None
    conf = facts.get(f"nodes.{role}.failure_type_confidence")
    fields = [f"nodes.{role}.predicted_failure_type", f"nodes.{role}.failure_type_confidence", f"taxonomy.{t}"]
    text = f"{TAXONOMY[t].title.lower()} ({_pct(conf)} confidence), meaning {facts[f'taxonomy.{t}']}"
    return text, fields


def template_claims(facts: Mapping[str, Any]) -> list[dict]:
    verdict = facts.get("verdict")
    tested = list(facts.get("agents_tested") or [])
    roots = list(facts.get("root_causes") or [])

    if verdict == "not_failed" or facts.get("original_correct") is True:
        return [{"text": "The pipeline's final answer was already correct, so there is no failure to explain.",
                 "fields": ["original_correct", "verdict"]}]

    outcome_fields = [f"nodes.{r}.outcome_after_intervention" for r in tested
                      if f"nodes.{r}.outcome_after_intervention" in facts]

    if verdict == "unattributed":
        claims = [{"text": "The final answer was wrong, but correcting any single agent did not make it correct, "
                           "so the causal test establishes no root cause.",
                   "fields": ["original_correct", "verdict"] + outcome_fields}]
        if "joint.fixed" in facts and facts["joint.repaired"]:
            claims.append({"text": f"Correcting {_the(facts['joint.repaired'])} together did not fix it either.",
                           "fields": ["joint.fixed", "joint.repaired"]})
        return claims

    if verdict == "inconclusive" or verdict not in ("root_cause", "joint_cause"):
        failed = [f"nodes.{r}.correction_failed" for r in tested if f"nodes.{r}.correction_failed" in facts]
        return [{"text": "The final answer was wrong, but corrections could not be completed for enough agents, "
                         "so the result is inconclusive and no root cause is established.",
                 "fields": ["original_correct", "verdict"] + failed}]

    claims: list[dict] = []
    if verdict == "joint_cause":
        claims.append({
            "text": f"The final answer was wrong and no single correction fixed it; the causal test attributes "
                    f"the failure jointly to {_the(roots)}.",
            "fields": ["original_correct", "verdict", "root_causes"] + outcome_fields})
        loo = [f"joint.leave_one_out.{r}" for r in roots if f"joint.leave_one_out.{r}" in facts]
        shares = _join([f"the {role_name(r)} {_pct(facts.get(f'nodes.{r}.blame'))}" for r in roots])
        claims.append({
            "text": f"Correcting them together made the answer correct and leaving any one of them uncorrected "
                    f"kept it wrong, so the blame is split: {shares}.",
            "fields": ["joint.fixed", "joint.repaired"] + loo + [f"nodes.{r}.blame" for r in roots]})
    else:
        primary = facts.get("primary_root_cause")
        if len(roots) > 1:
            claims.append({
                "text": f"The final answer was wrong; the causal test identifies {_the(roots)} as root causes, "
                        f"each of which fixes the answer on its own, with the {role_name(primary)} ranked first.",
                "fields": ["original_correct", "verdict", "root_causes", "tie", "primary_root_cause"]})
        else:
            claims.append({
                "text": f"The final answer was wrong, and the causal test identifies the {role_name(primary)} "
                        f"as the root cause.",
                "fields": ["original_correct", "verdict", "primary_root_cause"]})
        for r in roots[:2]:
            fixes, trials = facts.get(f"nodes.{r}.fixes"), facts.get(f"nodes.{r}.valid_trials")
            claims.append({
                "text": f"Correcting only the {role_name(r)}'s output made the final answer correct in {fixes} of "
                        f"{trials} replay trials, so it carries {_pct(facts.get(f'nodes.{r}.blame'))} of the blame.",
                "fields": [f"nodes.{r}.outcome_after_intervention", f"nodes.{r}.fixes",
                           f"nodes.{r}.valid_trials", f"nodes.{r}.blame"]})

    typed = [(r, _type_clause(facts, r)) for r in roots]
    for r, tc in typed:
        if tc:
            txt, flds = tc
            claims.append({"text": f"The classifier labels the {role_name(r)}'s failure as {txt}.", "fields": flds})

    others = [r for r in tested if r not in roots and f"nodes.{r}.blame" in facts]
    if others and all((facts.get(f"nodes.{r}.blame") or 0) == 0 for r in others):
        claims.append({
            "text": f"Correcting any other agent alone left the answer wrong: {_the(others)} "
                    f"{'each have' if len(others) > 1 else 'has'} 0% blame.",
            "fields": [f"nodes.{r}.blame" for r in others]
            + [f"nodes.{r}.outcome_after_intervention" for r in others
               if f"nodes.{r}.outcome_after_intervention" in facts]})
    return claims[:6]


def template_explanation(facts: Mapping[str, Any], *, attempts: int = 0, violations: Optional[list] = None,
                         fallback_reason: Optional[str] = None, token_usage: Optional[dict] = None) -> Explanation:
    claims = template_claims(facts)
    result = check_claims(claims, facts)
    if not result.passed:  # a template bug: never ship it silently
        raise ExplanationError(f"template explanation failed its own guardrails: {result.violations}")
    guardrail = {"passed": True, "attempts": attempts, "violations": list(violations or []),
                 "fallback_reason": fallback_reason}
    return _make(claims, facts, "template", None, guardrail, token_usage)


# ---------------------------------------------------------------------
# LLM
# ---------------------------------------------------------------------
def _resolve_model_name() -> str:
    try:  # importing the config raises without GEMINI_API_KEY; fakes don't need it
        from api.config.llm_client import EXPLANATION_MODEL

        return EXPLANATION_MODEL
    except Exception:  # noqa: BLE001
        return "gemini-3.6-flash"


@dataclass
class LLMExplainer:
    llm_client: Any
    model: Optional[str] = None
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    max_rate_limit_waits: int = DEFAULT_MAX_RATE_LIMIT_WAITS
    fallback: bool = True
    sleep: Callable[[float], None] = field(default=time.sleep, repr=False)

    def explain(self, facts: Mapping[str, Any]) -> Explanation:
        if self.llm_client is None:
            raise ExplanationError("LLMExplainer needs an llm_client")
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        model = self.model or _resolve_model_name()
        prompt = build_prompt(facts)
        usage: Optional[dict] = None
        history: list[str] = []
        attempt, waits, replies = 0, 0, 0
        while attempt < self.max_attempts:
            attempt += 1
            try:
                response = self.llm_client.models.generate_content(
                    model=model, contents=prompt, config={"response_mime_type": "application/json"})
            except Exception as exc:  # noqa: BLE001 - provider errors use up an attempt
                delay = transient_delay(exc, waits)
                if delay is not None and waits < self.max_rate_limit_waits:
                    waits += 1
                    attempt -= 1
                    self.sleep(delay + 1.0)
                    continue
                history.append(f"attempt {attempt}: LLM call failed: {_short(exc)}")
                continue
            usage = _add_usage(usage, _usage(response))
            replies += 1
            try:
                claims = parse_response(getattr(response, "text", "") or "")
            except ResponseFormatError as exc:
                problems = [str(exc)]
            else:
                result = check_claims(claims, facts)
                if result.passed:
                    guardrail = {"passed": True, "attempts": attempt, "violations": history,
                                 "fallback_reason": None}
                    return _make(claims, facts, "llm", model, guardrail, usage)
                problems = result.violations
            history += [f"attempt {attempt}: {p}" for p in problems]
            prompt = retry_prompt(facts, problems)

        if replies == 0:
            reason = f"the LLM was unavailable: all {self.max_attempts} attempt(s) failed with provider errors"
        else:
            reason = f"no LLM reply passed the guardrails in {self.max_attempts} attempt(s)"
        if not self.fallback:
            raise ExplanationError(reason + ": " + " | ".join(history))
        return template_explanation(facts, attempts=attempt, violations=history, fallback_reason=reason,
                                    token_usage=usage)


def explain_report(report: Mapping[str, Any], *, generator: str = "llm", llm_client=None,
                   **kwargs) -> Explanation:
    """Fact sheet from a blame report dict, then the chosen generator."""
    if generator not in GENERATORS:
        raise ValueError(f"unknown generator {generator!r}; use one of {GENERATORS}")
    facts = build_facts(report)
    if generator == "template":
        return template_explanation(facts)
    return LLMExplainer(llm_client, **kwargs).explain(facts)


__all__ = ["Explanation", "ExplanationError", "GENERATORS", "LLMExplainer", "transient_delay", "ROLES", "explain_report",
           "role_name", "template_claims", "template_explanation"]
