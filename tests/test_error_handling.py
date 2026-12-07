"""CT-4.5.4 — error handling, offline: malformed traces fail clearly before any
replay; provider outages never turn into results; LLM requests have a time
budget; an LLM run whose agents fell back is refused, not stored."""
import copy

import pytest

from causal_engine.blame import score_trace
from causal_engine.cases import CASES_BY_NAME, run_case
from causal_engine.intervention import ReferenceCorrector
from causal_engine.llm_resilience import (
    DeadlineExceeded,
    KeyRejected,
    PacedClient,
    QuotaExhausted,
    StopRun,
    provider_errors,
)
from causal_engine.replay import MalformedTraceError, validate_trace

CASE = CASES_BY_NAME["injected-stale-retrieval-1"]


@pytest.fixture(scope="module")
def trace():
    return run_case(CASE)[0].to_dict()


# ---------------------------------------------------------------- malformed traces
@pytest.mark.parametrize("mutate, message", [
    (lambda t: t["nodes"][1].pop("output"), "node 1 (retriever) has no output field"),
    (lambda t: t["nodes"][3].__setitem__("input", "garbage"), "node 3 (critic) input is not an object"),
    (lambda t: t["nodes"][2].__setitem__("agent_role", "judge"), "unknown agent_role 'judge'"),
    (lambda t: t["nodes"][2].__setitem__("agent_role", "planner"), "repeats agent_role 'planner'"),
    (lambda t: t["nodes"][2].__setitem__("sequence_index", 1), "repeats sequence_index 1"),
    (lambda t: t["nodes"][2].__setitem__("node_id", t["nodes"][0]["node_id"]), "repeats node_id"),
    (lambda t: t["nodes"][4].__setitem__("output", "text"), "output is neither an object nor null"),
    (lambda t: t["edges"].append({"source_node_id": "x", "target_node_id": "y"}), "doesn't connect two nodes"),
    (lambda t: t.__setitem__("nodes", []), "the trace has no nodes"),
])
def test_malformed_traces_fail_before_any_replay(trace, mutate, message):
    bad = copy.deepcopy(trace)
    mutate(bad)
    with pytest.raises(MalformedTraceError, match=message.replace("(", r"\(").replace(")", r"\)")):
        score_trace(bad, ReferenceCorrector(), CASE)


def test_valid_traces_pass_and_null_outputs_are_allowed(trace):
    assert validate_trace(trace) is not None
    ok = copy.deepcopy(trace)
    ok["nodes"][1]["output"] = None  # an agent that produced nothing is still replayable
    validate_trace(ok)
    many = copy.deepcopy(trace)
    for n in many["nodes"]:
        n["input"] = "x"
    with pytest.raises(MalformedTraceError, match=r"\+\d+ more|input is not an object"):
        validate_trace(many)


# ---------------------------------------------------------------- provider errors never become results
def test_provider_errors_are_found_in_nodes_and_joint_steps():
    report = {"nodes": [{"errors": ["attempt 1: LLM call failed: ServerError"]}, {"errors": ["schema invalid"]}],
              "joint": {"steps": [{"error": "attempt 2: LLM call failed: timeout"}, {"error": None}]}}
    assert provider_errors(report) == ["attempt 1: LLM call failed: ServerError", "attempt 2: LLM call failed: timeout"]
    assert provider_errors({"nodes": [{"errors": ["attempt 1: response is not a JSON object"]}]}) == []


# ---------------------------------------------------------------- time budget
class _Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class _Flaky:
    def __init__(self, errors):
        self.errors, self.models, self.calls = list(errors), self, 0

    def generate_content(self, **kw):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return "ok"


def test_deadline_stops_before_a_new_call_or_retry():
    clock = _Clock()
    fake = _Flaky([RuntimeError("503 UNAVAILABLE: overloaded")] * 3)
    paced = PacedClient(fake, deadline_s=12, clock=clock, sleep=clock.sleep, log=lambda m: None)
    with pytest.raises(DeadlineExceeded):
        paced.generate_content(model="m", contents="x")  # retries 5 s, 10 s: the second would pass 12 s
    assert fake.calls == 2 and clock.t == 5

    clock = _Clock()
    paced = PacedClient(_Flaky([]), rpm=6, deadline_s=8, clock=clock, sleep=clock.sleep, log=lambda m: None)
    assert paced.generate_content(model="m", contents="x") == "ok"
    with pytest.raises(DeadlineExceeded):
        paced.generate_content(model="m", contents="x")  # pacing would wait 10 s: past the 8 s budget
    assert clock.t == 0  # it never slept into the overrun
    assert issubclass(DeadlineExceeded, StopRun) and not issubclass(StopRun, Exception)
    assert issubclass(QuotaExhausted, StopRun) and issubclass(KeyRejected, StopRun)


# ---------------------------------------------------------------- an LLM run whose agents fell back
def test_llm_run_with_agent_fallbacks_is_refused(monkeypatch):
    from api import services

    class Down:
        def __init__(self):
            self.models = self

        def generate_content(self, **kw):
            raise ValueError("400 INVALID_ARGUMENT: bad request")  # not temporary: agents fall back

    monkeypatch.setattr(services, "get_llm_client", lambda: Down())
    with pytest.raises(services.LLMUnavailableError, match="fell back to their rule-based path"):
        services.execute_run(CASE["query"], use_llm=True, pipeline_kwargs=CASE["pipeline_kwargs"])
    # rule-based runs are unaffected
    trace, run, error = services.execute_run(CASE["query"], pipeline_kwargs=CASE["pipeline_kwargs"])
    assert error is None and run is not None


def test_deadlines_fit_inside_the_dashboard_and_proxy_timeouts():
    from api import services

    assert services.REPLAY_DEADLINE_S < 600 and services.EXPLAIN_DEADLINE_S <= 300 and services.RUN_DEADLINE_S <= 300


# ---------------------------------------------------------------- CT-4.5.3: keys never reach logs or stored errors
FAKE_KEY = "AIzaSyD" + "x" * 32


def test_redact_masks_keys_in_provider_texts():
    from causal_engine.llm_resilience import redact

    text = (f"400 API key not valid. key={FAKE_KEY} url=https://x/v1/models?key={FAKE_KEY}&alt=json "
            f"{{'x-goog-api-key': '{FAKE_KEY}'}} token: abc123")
    out = redact(text)
    assert FAKE_KEY not in out and "abc123" not in out and out.count("[REDACTED]") >= 4
    assert redact("503 UNAVAILABLE: the model is overloaded") == "503 UNAVAILABLE: the model is overloaded"


def test_provider_errors_are_redacted_before_logs_exceptions_and_reports():
    from causal_engine.llm_corrector import _short

    logged = []
    paced = PacedClient(_Flaky([RuntimeError(f"PERMISSION_DENIED for key {FAKE_KEY}")]), log=logged.append)
    with pytest.raises(KeyRejected) as info:
        paced.generate_content(model="m", contents="x")
    assert FAKE_KEY not in str(info.value)
    clock = _Clock()
    paced = PacedClient(_Flaky([RuntimeError(f"503 UNAVAILABLE ?key={FAKE_KEY}")]), clock=clock,
                        sleep=clock.sleep, log=logged.append)
    assert paced.generate_content(model="m", contents="x") == "ok"
    assert logged and not any(FAKE_KEY in m for m in logged)
    assert FAKE_KEY not in _short(RuntimeError(f"bad request key={FAKE_KEY}"))  # stored in report errors


# ---------------------------------------------------------------- CT-4.5.2: traces beyond the 5-agent engine
def test_a_12_node_trace_is_refused_with_a_clear_reason(trace):
    """The replay engine re-executes the five pipeline agents by role
    (docs/CausalTrace_Performance.md §3). A larger DAG is rejected up front,
    with the reason, instead of failing halfway through the replays."""
    big = copy.deepcopy(trace)
    for i in range(5, 12):
        extra = copy.deepcopy(trace["nodes"][i % 5])
        extra.update(node_id=f"extra-{i}", agent_role=f"agent_{i}", sequence_index=i)
        big["nodes"].append(extra)
    with pytest.raises(MalformedTraceError, match="unknown agent_role 'agent_5'"):
        validate_trace(big)


def test_scoring_a_trace_stays_fast():
    """Regression guard: the reference replay of a whole trace (every single-
    agent replay + joint repair) took ~15 ms median on the dev machine."""
    import time

    t = run_case(CASE)[0].to_dict()
    t0 = time.perf_counter()
    for _ in range(5):
        score_trace(t, ReferenceCorrector(), CASE)
    assert (time.perf_counter() - t0) / 5 < 1.0
