"""Runs the toy pipeline under a Trace for the API (CT-1.4.2)."""
import copy
import logging
import os
import sys
import warnings
from pathlib import Path

# agents/ modules import each other as top-level modules (see pytest.ini).
_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from instrumentation.instrument import Trace, active_trace  # noqa: E402
from pipeline import run_pipeline  # noqa: E402

from causal_engine.llm_resilience import redact  # noqa: E402

# failure type -> run_pipeline kwargs (same hooks as CT-1.1.8 .. 1.1.11).
# Only meaningful on a matching query (e.g. stale_retrieval needs a policy lookup).
INJECTION_KWARGS: dict[str, dict] = {
    "hallucinated_tool_arg": {"force_order_id": "1099"},
    "schema_mismatch": {"force_amount": "49.99 dollars"},
    "stale_retrieval": {"force_policy_id": "standard_30_day"},
    "context_truncation": {"truncate_fields": ["order_date", "status"]},
}


class LLMUnavailableError(RuntimeError):
    pass


log = logging.getLogger("causaltrace.api")

# CT-4.5.4: time budgets per request (seconds). No new Gemini call or retry
# starts after the budget; the request then fails with 504 and saves nothing.
# The dashboard waits up to 10 min and nginx 11 min, so the defaults stay under.
RUN_DEADLINE_S = float(os.environ.get("RUN_DEADLINE_S", "180"))
REPLAY_DEADLINE_S = float(os.environ.get("REPLAY_DEADLINE_S", "540"))
EXPLAIN_DEADLINE_S = float(os.environ.get("EXPLAIN_DEADLINE_S", "180"))


def get_resilient_client(deadline_s: float):
    """The Gemini client wrapped in causal_engine.llm_resilience.PacedClient:
    LLM_RPM calls/min (0 = unpaced), temporary errors retried with backoff,
    and stop signals (quota used up, key rejected, deadline) that the routes
    turn into 503/504 without saving anything."""
    from causal_engine.llm_resilience import PacedClient

    return PacedClient(get_llm_client(), float(os.environ.get("LLM_RPM", "0") or 0), deadline_s=deadline_s,
                       log=log.info)


def get_llm_client():
    """Imported lazily: api.config.llm_client raises at import if GEMINI_API_KEY is unset."""
    try:
        from api.config.llm_client import client
    except Exception as exc:  # noqa: BLE001
        raise LLMUnavailableError(redact(str(exc))) from exc
    return client


def execute_run(
    query: str,
    injected_failure_type: str | None = None,
    use_llm: bool = False,
    pipeline_kwargs: dict | None = None,
):
    """Returns (trace, pipeline_run | None, exception | None). Never raises
    pipeline errors, so the caller can persist a partial trace as `failed`.
    `pipeline_kwargs` (CT-1.7.3: from a stored test case) wins over the
    injected_failure_type lookup."""
    if pipeline_kwargs is not None:
        kwargs = copy.deepcopy(pipeline_kwargs)
    else:
        kwargs = copy.deepcopy(INJECTION_KWARGS.get(injected_failure_type or "", {}))
    llm_client = get_resilient_client(RUN_DEADLINE_S) if use_llm else None
    trace = Trace()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            with active_trace(trace):
                run = run_pipeline(query, llm_client=llm_client, **kwargs)
        except Exception as exc:  # noqa: BLE001
            return trace, None, exc
    # CT-4.5.4: an agent that fell back to its rule-based path because the LLM
    # failed would be stored as an LLM run that partly isn't one. Refuse it.
    fallbacks = [redact(str(w.message)) for w in caught if "falling back" in str(w.message)]
    if use_llm and fallbacks:
        raise LLMUnavailableError(f"{len(fallbacks)} agent(s) fell back to their rule-based path because the LLM "
                                  f"call failed (first: {fallbacks[0][:160]}); nothing was saved")
    return trace, run, None