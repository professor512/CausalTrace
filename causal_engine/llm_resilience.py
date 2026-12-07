"""
Resilient LLM calls — CausalTrace (CT-4.3, moved here and extended in CT-4.5.4)

    client = PacedClient(raw_client, rpm=12, deadline_s=600)

Wraps a google-genai client (anything with `.models.generate_content`):

  * pacing: at most `rpm` calls per minute;
  * temporary provider errors (429 with the server's hint, 503 / overloaded,
    timeouts) retried with backoff, MAX_WAITS times, before a caller sees them;
  * stop signals for conditions where continuing would only produce wrong
    results: QuotaExhausted (a retry hint over MAX_HINT_WAIT_S, i.e. a daily
    quota is used up), KeyRejected (invalid key / no permission / suspended
    project), DeadlineExceeded (the request's time budget is spent).

The stop signals derive from BaseException ON PURPOSE. The agents, the LLM
corrector and the explainer catch `Exception` to fall back or to count a
failed attempt; a provider outage handled that way turns into a wrong
result (a fallback answer, a failed correction, a distorted verdict). These
propagate past them to the caller, which stops cleanly and saves nothing.

Used by the evaluation runners (evaluation/llm_subset.py, llm_corrector_eval.py)
and by the API (api/services.py).
"""
from __future__ import annotations

import re
import time
from typing import Callable, Optional


def transient_delay(exc, waits):
    from explain.generator import transient_delay as _td  # lazy: explain imports causal_engine

    return _td(exc, waits)


MAX_WAITS = 6  # temporary-error retries per call before the error reaches the agent
MAX_HINT_WAIT_S = 300.0  # a longer retry hint means a daily quota is used up: stop, don't wait


class StopRun(BaseException):
    """Stop the whole LLM run now; nothing is saved for the current item.
    A BaseException on purpose: the agents and the LLM corrector catch
    `Exception` and would otherwise turn it into a fallback or a failed
    correction, i.e. a wrong result. The run loops catch it and stop
    cleanly; the next run resumes."""


class QuotaExhausted(StopRun):
    """The provider asked for a wait longer than MAX_HINT_WAIT_S (a daily
    quota is used up)."""


class KeyRejected(StopRun):
    """The provider rejected the API key or the project (invalid key, no
    permission, API not enabled): every further call would fail the same way."""


class DeadlineExceeded(StopRun):
    """The time budget of this request (`deadline_s`) is spent: no new call or
    retry is started after it (a call already in flight finishes or times out)."""


_KEY_REJECTED = ("API_KEY_INVALID", "API key not valid", "PERMISSION_DENIED", "UNAUTHENTICATED",
                 "SERVICE_DISABLED", "has not been used in project")


# CT-4.5.3: provider error texts can echo a request URL or the key itself.
# Everything this module (and the code that reports provider errors) puts in a
# log, an exception, a stored report or an HTTP response goes through this.
_SECRET_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),                       # Google API keys
    re.compile(r"(?i)((?:api[_-]?key|key|token|x-goog-api-key)[\"']?\s*[=:]\s*[\"']?)[^\s&\"',}]+"),
)


def redact(text: str) -> str:
    """`text` with anything that looks like an API key replaced by [REDACTED]."""
    text = _SECRET_PATTERNS[0].sub("[REDACTED]", str(text))
    return _SECRET_PATTERNS[1].sub(lambda m: m.group(1) + "[REDACTED]", text)


def _retry_delay(exc: BaseException, waits: int) -> Optional[float]:
    delay = transient_delay(exc, waits)
    if delay is not None:
        return delay
    text = f"{type(exc).__name__} {exc}".lower()
    if "timeout" in text or "timed out" in text:
        return min(10.0 * (waits + 1), 60.0)
    return None


class PacedClient:
    """Wraps a google-genai client: at most `rpm` generate_content calls per
    minute, temporary errors retried with backoff (MAX_WAITS times) before
    they reach the caller, and an optional per-instance `deadline_s`.
    `clock`/`sleep`/`log` are injectable for tests."""

    def __init__(self, client, rpm: float = 0.0, *, deadline_s: Optional[float] = None,
                 clock: Callable = time.monotonic, sleep: Callable = time.sleep, log: Callable = print):
        self._client, self._interval = client, (60.0 / rpm if rpm else 0.0)
        self._clock, self._sleep, self._log = clock, sleep, log
        self._deadline = clock() + deadline_s if deadline_s else None
        self._last: Optional[float] = None
        self.models = self
        self.calls = 0
        self.retries = 0

    def _check_deadline(self, extra: float = 0.0) -> None:
        if self._deadline is not None and self._clock() + extra > self._deadline:
            raise DeadlineExceeded("the request's time budget is spent; nothing was saved")

    def generate_content(self, **kwargs):
        waits = 0
        while True:
            if self._interval and self._last is not None:
                wait = self._last + self._interval - self._clock()
                if wait > 0:
                    self._check_deadline(wait)
                    self._sleep(wait)
            self._check_deadline()
            self._last = self._clock()
            self.calls += 1
            try:
                return self._client.models.generate_content(**kwargs)
            except Exception as exc:  # noqa: BLE001 - classify, retry or re-raise
                text = redact(f"{exc}")
                if any(marker in text for marker in _KEY_REJECTED):
                    raise KeyRejected(f"the provider rejected the API key / project: {text[:240]}") from exc
                delay = _retry_delay(exc, waits)
                if delay is not None and delay > MAX_HINT_WAIT_S:
                    raise QuotaExhausted(f"the provider asks to wait {delay / 3600:.1f} h, so a daily quota is "
                                         f"probably used up: {text[:160]}") from exc
                if delay is None or waits >= MAX_WAITS:
                    self._log(f"    provider error (not retried): {type(exc).__name__}: {text[:240]}")
                    raise
                waits += 1
                self.retries += 1
                self._check_deadline(delay)
                self._log(f"    provider error, retry {waits}/{MAX_WAITS} in {delay:.0f}s: {text[:100]}")
                self._sleep(delay)




def provider_errors(report: dict) -> list[str]:
    """LLM-call failures inside a blame report's corrections (per node and in
    the joint repair). A report with any of them reflects the provider's
    outage, not the model's corrections, so it must not be stored or scored."""
    errs = [e for n in report.get("nodes", []) for e in (n.get("errors") or [])]
    errs += [st.get("error") or "" for st in ((report.get("joint") or {}).get("steps") or [])]
    return [e for e in errs if "LLM call failed" in e]
