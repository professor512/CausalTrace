"""Runs the toy pipeline under a Trace for the API (CT-1.4.2)."""
import copy
import sys
from pathlib import Path

# agents/ modules import each other as top-level modules (see pytest.ini).
_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from instrumentation.instrument import Trace, active_trace  # noqa: E402
from pipeline import run_pipeline  # noqa: E402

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


def get_llm_client():
    """Imported lazily: api.config.llm_client raises at import if GEMINI_API_KEY is unset."""
    try:
        from api.config.llm_client import client
    except Exception as exc:  # noqa: BLE001
        raise LLMUnavailableError(str(exc)) from exc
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
    llm_client = get_llm_client() if use_llm else None
    trace = Trace()
    try:
        with active_trace(trace):
            run = run_pipeline(query, llm_client=llm_client, **kwargs)
    except Exception as exc:  # noqa: BLE001
        return trace, None, exc
    return trace, run, None