# CausalTrace — Error Handling (CT-4.5.4)

**Rule:** a failure of the *provider* (Gemini down, quota used up, key
rejected, too slow) must never turn into a *result*: a blame score, a stored
replay batch or an "LLM run" that partly wasn't one. Either the request
finishes with real model output, or it stops, saves nothing and says why.
Explanations are the one exception: they have an honest fallback (the
template, built from the same facts).

## What happens when…

| Situation | Where | Behaviour | HTTP |
|---|---|---|---|
| Temporary provider error (429 per-minute, 503 overloaded, timeout) | `PacedClient` (`causal_engine/llm_resilience.py`) | retried with backoff, up to 6 times, honouring the provider's retry hint | — |
| Daily quota used up (retry hint > 5 min) | `PacedClient` → `QuotaExhausted` | stops at once; nothing saved | 503 |
| Key invalid / project suspended / API disabled | `PacedClient` → `KeyRejected` | stops at once; nothing saved | 503 |
| Request past its time budget | `PacedClient` → `DeadlineExceeded` (checked before every call, pacing wait and retry) | stops; nothing saved | 504 |
| An LLM correction failed (after retries) during a replay | `replay_service` via `provider_errors()` | the whole replay is refused; nothing saved ("retry later, or use the reference corrector") | 503 |
| An agent fell back to its rule-based path during an LLM run | `services.execute_run` | the run is refused; nothing saved | 503 |
| LLM explanation can't be generated | `explain_service` | template explanation, `guardrail.fallback_reason = "LLM stopped: …"` | 201 |
| `GEMINI_API_KEY` not set | `services.get_llm_client` | LLM paths refused; reference / template still work | 503 |
| Malformed stored trace (missing output, unknown/duplicate role, duplicate sequence, non-object input, dangling edge, no nodes) | `validate_trace` (`causal_engine/replay.py`), called by `score_trace` | `MalformedTraceError` listing up to 8 problems, before any replay | 422 |
| Trace with agents beyond the 5-agent pipeline | same | refused with the reason (docs/CausalTrace_Performance.md §3) | 422 |

`StopRun` (the base of `QuotaExhausted`, `KeyRejected`, `DeadlineExceeded`)
subclasses `BaseException`, not `Exception`, on purpose: agents and the
corrector catch `Exception` to fall back or record a failed correction, and
must not swallow a provider outage into a wrong-but-plausible result.

Provider error texts are passed through `redact()` before they reach a log,
an exception, a stored report or an HTTP response (docs/CausalTrace_Security.md).

## Time budgets

| Request | Default | Env var |
|---|---:|---|
| `POST /runs` with `use_llm` | 180 s | `RUN_DEADLINE_S` |
| `POST /runs/{id}/replay` with the LLM corrector | 540 s | `REPLAY_DEADLINE_S` |
| `POST /runs/{id}/explain` with the LLM generator | 180 s | `EXPLAIN_DEADLINE_S` |
| Calls per minute (0 = unpaced) | 0 | `LLM_RPM` |

All are under nginx's 660 s proxy timeout, so the dashboard gets the API's
504 and its message rather than a bare gateway error. A single provider call
has its own 90 s timeout (`LLM_TIMEOUT_S`). The budget bounds when a new call
or retry may start, so a request can overrun by at most one call.

## Corrector prompt v3

Also part of this task: the critic's refund check reads the order total
internally (agents/critic.py), the hidden state behind the last LLM-corrector
misses in CT-4.4.1. Prompt v3 gives the critic's corrector the same read-only
order record, for refunds only. It's offline-tested (the prompt carries the
record for refund critics and nothing for the others). It hasn't been measured
with the LLM yet: `run_evaluation.py --refined` resumes into the v2 results
file, so a v3 run needs its own output path first. That's a small follow-up,
best done with the CT-4.4.3 LLM work, using the same free-tier keys.

Tests: `tests/test_error_handling.py` (offline) and
`tests/test_error_handling_api.py` (FastAPI, in CI).
