"""
Guardrails against hallucinated claims — CausalTrace (CT-3.2.3)

    claims = parse_response(llm_text)          # [{"text": ..., "fields": [...]}, ...]
    result = check_claims(claims, facts)       # GuardrailResult(passed, violations)

An explanation is a list of sentences ("claims"), and every sentence must
cite the fact ids (explain/facts.py) it relies on. Enforced in code, not
trusted to the model (architecture §6):

  1. structure    1-6 sentences, each non-empty, <= 300 chars, citing >= 1 id
  2. citations    every cited id exists in this run's fact sheet
  3. numbers      every number in a sentence equals a cited numeric fact
                  (as given, rounded to 2 dp, as a percentage of a 0-1 value,
                  or the length of a cited list): no "14 days", no "3 retries"
  4. agents       every agent named in a sentence is one a cited fact is about
  5. types        every failure type named is the value of a cited
                  predicted-type fact (citing only its definition is not enough)
  6. causality    a positive causal claim ("root cause", "caused",
                  "responsible", ...) may only name agents with blame > 0, and
                  none at all when the verdict established no root cause
  7. quotes       text in double quotes or backticks must be a cited fact's
                  value or id
  8. content      no words about the run's *data* (DOMAIN_TERMS: policy,
                  order, refund, customer, days, ...) unless a cited fact's
                  value contains them: the model never saw the trace, so any
                  such statement is invented. The list is the toy pipeline's
                  vocabulary; a new pipeline would extend it.
  9. coverage     the whole explanation states the verdict: it names every
                  root cause, or cites `verdict` when there is none

What they cannot catch: a fabricated *mechanism* phrased in general words
("because it ignored the context"). That is what the human-eval pass
(CT-3.2.4) is for, and why the prompt forbids "why" speculation.

Checks are deliberately conservative: a sentence that fails any of them is
rejected even if a human would find it harmless. The generator then retries
with the violations fed back, and finally falls back to the deterministic
template, which is tested to always pass.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from classifier.taxonomy import TAXONOMY
from explain.facts import ROLES, roles_of_fact

MAX_SENTENCES = 6
MAX_SENTENCE_CHARS = 300

_ROLE_PATTERNS = {
    "planner": r"planner",
    "retriever": r"retriever",
    "tool_caller": r"tool[\s_-]?caller",
    "critic": r"critic",
    "executor": r"executor",
}
_ROLE_RE = {r: re.compile(rf"\b{p}s?\b", re.I) for r, p in _ROLE_PATTERNS.items()}
_TYPE_RE = {
    t: re.compile(
        "|".join(re.escape(form) for form in {t, t.replace("_", " "), d.title.lower()}), re.I)
    for t, d in TAXONOMY.items() if t != "other"  # "other" is too common a word to detect
}
_NUMBER = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(\s*%|\s*percent\b)?", re.I)
_CAUSAL = re.compile(
    r"root[\s-]?causes?|\bcaused\b|\bcausing\b|\bresponsible\b|\bculprit\b|\bat fault\b|"
    r"\bto blame\b|\bblamed for\b|\bsource of the (failure|error|problem)\b", re.I)
_NEGATION = re.compile(
    r"\b(not|no|never|none|neither|nor|without|cannot|can't|isn't|wasn't|weren't|aren't|didn't|doesn't)\b", re.I)
_QUOTE = re.compile(r"\"([^\"]+)\"|“([^”]+)”|`([^`]+)`")  # not '...': possessives
_NO_ROOT_CAUSE = ("unattributed", "inconclusive", "not_failed")
_ROOT_FACTS = ("primary_root_cause", "root_causes", "contributors", "verdict")
# Words that can only come from the trace's content (toy pipeline: customer
# support for orders, returns and refunds), which the prompt never contains.
DOMAIN_TERMS = (
    "policy", "policies", "order", "orders", "refund", "refunds", "return window", "electronic",
    "electronics", "gift card", "customer", "user", "price", "amount", "dollar", "$", "day", "days",
    "item", "product", "headphones", "laptop", "blender", "warranty", "shipping", "delivered",
    "in transit", "eligible", "eligibility",
)
_DOMAIN_RE = [(t, re.compile(r"(?<![\w$])" + re.escape(t) + r"(?!\w)", re.I)) for t in DOMAIN_TERMS]


@dataclass
class GuardrailResult:
    passed: bool
    violations: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"passed": self.passed, "violations": list(self.violations)}


class ResponseFormatError(ValueError):
    """The model's reply isn't the JSON shape the prompt asks for."""


def _strip_fences(text: str) -> str:
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        if t.rstrip().endswith("```"):
            t = t.rstrip()[:-3]
    return t.strip()


def parse_response(text: str) -> list[dict]:
    """`{"sentences": [{"text": str, "fields": [str]}]}` -> list of claims."""
    try:
        data = json.loads(_strip_fences(text))
    except ValueError as exc:
        raise ResponseFormatError(f"reply is not JSON: {exc}") from exc
    if not isinstance(data, Mapping) or not isinstance(data.get("sentences"), list):
        raise ResponseFormatError('reply must be a JSON object with a "sentences" list')
    claims = []
    for i, s in enumerate(data["sentences"], 1):
        if not isinstance(s, Mapping):
            raise ResponseFormatError(f"sentence {i} is not an object")
        fields = s.get("fields")
        if not isinstance(fields, list) or not all(isinstance(f, str) for f in fields):
            raise ResponseFormatError(f'sentence {i}: "fields" must be a list of fact ids')
        if not isinstance(s.get("text"), str):
            raise ResponseFormatError(f'sentence {i}: "text" must be a string')
        claims.append({"text": s["text"].strip(), "fields": list(dict.fromkeys(fields))})
    return claims


# ---------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------
def roles_mentioned(text: str) -> set:
    return {r for r, rx in _ROLE_RE.items() if rx.search(text)}


def types_mentioned(text: str) -> set:
    return {t for t, rx in _TYPE_RE.items() if rx.search(text)}


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _number_ok(token: float, is_pct: bool, cited: list) -> bool:
    for v in cited:
        if isinstance(v, list):
            if not is_pct and token == len(v):
                return True
            continue
        if not _is_number(v):
            continue
        if is_pct:
            if 0.0 <= v <= 1.0 and abs(token - 100.0 * v) <= 0.51:
                return True
        elif abs(token - v) <= 0.0051 or (float(v).is_integer() and token == v):
            return True
    return False


def _quoted(text: str) -> list:
    return [next(g for g in m.groups() if g) for m in _QUOTE.finditer(text)]


def _value_strings(v) -> set:
    vals = v if isinstance(v, list) else [v]
    return {str(x).lower() for x in vals if x is not None}


# ---------------------------------------------------------------------
# the check
# ---------------------------------------------------------------------
def check_claims(claims: list[Mapping], facts: Mapping[str, Any]) -> GuardrailResult:
    v: list[str] = []
    if not claims:
        return GuardrailResult(False, ["the explanation has no sentences"])
    if len(claims) > MAX_SENTENCES:
        v.append(f"too many sentences ({len(claims)} > {MAX_SENTENCES})")

    verdict = facts.get("verdict")
    blamed = {r for r in ROLES if (facts.get(f"nodes.{r}.blame") or 0) > 0}
    all_text = []
    cited_anywhere: set = set()

    for i, c in enumerate(claims, 1):
        text, fields = c.get("text") or "", list(c.get("fields") or [])
        tag = f"sentence {i}"
        all_text.append(text)
        if not text:
            v.append(f"{tag}: empty text")
            continue
        if len(text) > MAX_SENTENCE_CHARS:
            v.append(f"{tag}: longer than {MAX_SENTENCE_CHARS} characters")
        if not fields:
            v.append(f"{tag}: cites no fact ids")
        unknown = [f for f in fields if f not in facts]
        if unknown:
            v.append(f"{tag}: cites ids that are not in the fact sheet: {unknown}")
        known = [f for f in fields if f in facts]
        cited_anywhere.update(known)
        cited_values = [facts[f] for f in known]

        # numbers
        for m in _NUMBER.finditer(text):
            token, is_pct = float(m.group(1)), bool(m.group(2))
            if not _number_ok(token, is_pct, cited_values):
                v.append(f"{tag}: the number {m.group(0).strip()!r} does not match any cited fact")

        # agents
        grounded_roles = set()
        for f in known:
            grounded_roles |= roles_of_fact(f, facts[f])
        named = roles_mentioned(text)
        for r in sorted(named - grounded_roles):
            v.append(f"{tag}: names the {r} but cites no fact about it")

        # failure types
        predicted = {facts[f] for f in known if f == "failure_type" or f.endswith(".predicted_failure_type")}
        for t in sorted(types_mentioned(text) - predicted):
            v.append(f"{tag}: names failure type {t!r} but cites no fact predicting it")

        # causal claims
        if _CAUSAL.search(text) and not _NEGATION.search(text):
            if verdict in _NO_ROOT_CAUSE and named:
                v.append(f"{tag}: claims a cause although the verdict is {verdict!r} (no root cause established)")
            for r in sorted(named - blamed):
                v.append(f"{tag}: calls the {r} a cause but its blame is 0")

        # content the model was never shown
        cited_text = " ".join(" ".join(_value_strings(facts[f])) for f in known)
        for term, rx in _DOMAIN_RE:
            if rx.search(text) and not rx.search(cited_text):
                v.append(f"{tag}: mentions {term!r}, which no cited fact contains (the trace was not shown)")

        # quotes
        allowed = set()
        for f in known:
            allowed |= _value_strings(facts[f])
        allowed |= {f.lower() for f in known}
        for q in _quoted(text):
            if q.lower() not in allowed:
                v.append(f"{tag}: quotes {q!r}, which is not a cited fact value")

    # coverage
    joined = " ".join(all_text)
    if verdict in ("root_cause", "joint_cause"):
        roots = list(facts.get("root_causes") or [])
        missing = [r for r in roots if r not in roles_mentioned(joined)]
        if missing:
            v.append(f"the explanation never names the root cause(s): {missing}")
        if not cited_anywhere & set(_ROOT_FACTS):
            v.append("no sentence cites the verdict or root-cause facts")
    elif verdict is not None and "verdict" not in cited_anywhere:
        v.append(f"the verdict is {verdict!r}; some sentence must cite `verdict`")
    return GuardrailResult(not v, v)


__all__ = ["DOMAIN_TERMS", "GuardrailResult", "MAX_SENTENCES", "ResponseFormatError", "check_claims", "parse_response",
           "roles_mentioned", "types_mentioned"]
