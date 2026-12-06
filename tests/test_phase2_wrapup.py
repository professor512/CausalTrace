"""CT-2.5.1 / 2.5.3 — Phase 2 validation sweep and milestone demo, offline:
the in-memory backend, the ground-truth checks, the report, the HTTP client
(fake transport) and the demo flow. No Postgres, no running API, no API key."""
import copy
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import phase2_demo  # noqa: E402
import phase2_validation  # noqa: E402
from phase2_backends import (  # noqa: E402
    ALL_CASES,
    BackendError,
    HttpBackend,
    InMemoryBackend,
    default_api_key,
)

from causal_engine.cases import CASES, MULTI_FAULT_CASES  # noqa: E402
from tool_safety import live_execution_counts  # noqa: E402

EVERY = CASES + MULTI_FAULT_CASES


# ---------------------------------------------------------------------
# CT-2.5.1 — the sweep
# ---------------------------------------------------------------------
def test_offline_sweep_passes_every_case():
    results = phase2_validation.run_sweep(InMemoryBackend(), EVERY, log=lambda *_: None)
    assert [r["case"] for r in results] == [c["name"] for c in EVERY]
    assert all(r["passed"] for r in results), [r for r in results if not r["passed"]]
    s = phase2_validation.summarize(results)
    assert (s["top1_correct"], s["injected"]) == (4, 4)
    assert (s["false_positives"], s["golden"]) == (0, 5)
    assert (s["multi_correct"], s["multi"]) == (1, 1)
    assert s["mean_truth_blame"] == 1.0 and s["passed"] == s["cases"] == 10


def test_sweep_never_executes_a_live_tool():
    backend = InMemoryBackend()
    runs = [(c, backend.create_run(c["name"])) for c in EVERY]  # original runs may act
    before = live_execution_counts()
    for _, run in runs:
        backend.replay(run["run_id"])
    assert live_execution_counts() == before


def _one(name):
    backend = InMemoryBackend()
    run = backend.create_run(name)
    return ALL_CASES[name], run, backend.replay(run["run_id"])


def test_evaluate_flags_a_wrong_root_cause():
    case, run, detail = _one("injected-stale-retrieval-1")
    bad = copy.deepcopy(detail)
    bad["primary_root_cause"] = "critic"
    for n in bad["nodes"]:
        n["blame"] = 1.0 if n["agent_role"] == "critic" else 0.0
    r = phase2_validation.evaluate(case, run, bad)
    assert not r["passed"]
    assert any("primary root cause critic" in p for p in r["problems"])
    assert any("does not have the highest blame" in p for p in r["problems"])


def test_evaluate_flags_a_false_positive_on_a_golden_run():
    case, run, detail = _one("golden-2")
    bad = copy.deepcopy(detail)
    bad["nodes"][1]["blame"] = 0.4
    r = phase2_validation.evaluate(case, run, bad)
    assert not r["passed"] and any("false positive" in p for p in r["problems"])


def test_evaluate_flags_a_run_that_was_not_wrong():
    case, run, detail = _one("injected-hallucinated-tool-arg-1")
    r = phase2_validation.evaluate(case, dict(run, is_correct=True), detail)
    assert "injected run was not wrong" in r["problems"]


def test_evaluate_multi_fault_requires_joint_cause():
    case, run, detail = _one("injected-multi-fault-1")
    assert phase2_validation.evaluate(case, run, detail)["passed"]
    bad = dict(detail, verdict="root_cause", root_causes=["critic"])
    assert not phase2_validation.evaluate(case, run, bad)["passed"]


def test_markdown_report():
    results = phase2_validation.run_sweep(InMemoryBackend(), EVERY, log=lambda *_: None)
    md = phase2_validation.render_markdown(
        results, phase2_validation.summarize(results),
        {"when": "now", "backend": "offline", "corrector": "reference", "trials": 1, "seconds": 0.1})
    assert "| injected-stale-retrieval-1 | False | root_cause | 0% | 100% | 0% | 0% | 0% |" in md
    assert "**4/4** injected cases" in md and "**0/5** golden cases" in md
    assert "**Overall: PASS** (10/10 checks)" in md


def test_validation_cli_offline_writes_report(tmp_path, capsys):
    out = tmp_path / "results" / "phase2.md"
    assert phase2_validation.main(["--offline", "--include-multi", "--out", str(out)]) == 0
    assert "Overall: PASS" in out.read_text()
    capsys.readouterr()
    assert phase2_validation.main(["--offline", "--json"]) == 0
    out = capsys.readouterr().out
    payload = json.loads(out[out.index("{\n"):])
    assert payload["summary"]["passed"] == payload["summary"]["cases"] == 9


class FlakyBackend(InMemoryBackend):
    def replay(self, run_id, **kw):
        raise BackendError("boom", 422)


def test_sweep_records_per_case_errors_but_stops_on_auth_errors():
    results = phase2_validation.run_sweep(FlakyBackend(), CASES[:2], log=lambda *_: None)
    assert [r["verdict"] for r in results] == ["error", "error"] and not results[0]["passed"]

    class AuthFail(InMemoryBackend):
        def create_run(self, name):
            raise BackendError("401", 401)

    with pytest.raises(BackendError):
        phase2_validation.run_sweep(AuthFail(), CASES[:2], log=lambda *_: None)


# ---------------------------------------------------------------------
# HTTP client (fake transport)
# ---------------------------------------------------------------------
class FakeTransport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append((method, url, headers, json.loads(body) if body else None))
        status, payload = self.responses.pop(0)
        return status, json.dumps(payload).encode()


def test_http_backend_requests():
    t = FakeTransport((201, {"run_id": "r1"}), (201, {"replay_batch_id": "b1"}), (200, {"items": [], "total": 0}))
    api = HttpBackend("http://x:8000/", api_key="k", transport=t)
    api.create_run("golden-2")
    api.replay("r1", corrector="llm", trials=3)
    api.list_replays("r1")
    assert [(m, u) for m, u, _, _ in t.calls] == [
        ("POST", "http://x:8000/runs"), ("POST", "http://x:8000/runs/r1/replay"),
        ("GET", "http://x:8000/runs/r1/replays")]
    assert t.calls[0][2]["X-API-Key"] == "k" and t.calls[0][3] == {"test_case_name": "golden-2"}
    assert t.calls[1][3] == {"corrector": "llm", "trials": 3, "joint_fallback": True}


def test_http_backend_errors_explain_themselves():
    api = HttpBackend("http://x", api_key="bad", transport=FakeTransport((401, {"detail": "Invalid API key"})))
    with pytest.raises(BackendError, match="printenv API_KEYS") as exc:
        api.health()
    assert exc.value.status == 401
    api = HttpBackend("http://x", api_key="k", transport=FakeTransport((422, {"detail": "no test case"})))
    with pytest.raises(BackendError, match="422: no test case"):
        api.replay("r1")


def test_default_api_key(monkeypatch):
    monkeypatch.delenv("CAUSALTRACE_API_KEY", raising=False)
    monkeypatch.setenv("API_KEYS", "dev:abc, other:def")
    assert default_api_key() == "abc"
    monkeypatch.setenv("CAUSALTRACE_API_KEY", "override")
    assert default_api_key() == "override"


# ---------------------------------------------------------------------
# CT-2.5.3 — the demo
# ---------------------------------------------------------------------
INJECTED = [c["name"] for c in EVERY if c["category"] == "injected_failure"]


@pytest.mark.parametrize("name", INJECTED)
def test_demo_names_the_injected_root_cause(name, capsys):
    assert phase2_demo.run_demo(InMemoryBackend(), name) is True
    out = capsys.readouterr().out
    assert "correct?    : False" in out and "Result: root cause matches the injected fault" in out
    assert "correct after this one change?" in out or "joint repair" in out


def test_demo_reports_a_mismatch(capsys):
    class WrongBlame(InMemoryBackend):
        def replay(self, run_id, **kw):
            d = super().replay(run_id, **kw)
            return dict(d, root_causes=["planner"], primary_root_cause="planner")

    assert phase2_demo.run_demo(WrongBlame(), "injected-stale-retrieval-1") is False
    assert "MISMATCH" in capsys.readouterr().out


def test_demo_cli_offline_exit_code():
    assert phase2_demo.main(["--offline", "--case", "injected-schema-mismatch-1"]) == 0
