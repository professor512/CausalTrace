"""scripts/phase3_demo.py (CT-3.7.1) against a fake stack that runs the real
pipeline, blame scoring and classifier in-process, so the test covers both the
script's logic and the outcomes the demo relies on (each case's verdict, root
cause and failure type). The real stack is covered by the CI smoke test."""
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from causal_engine.blame import score_trace
from causal_engine.cases import CASES_BY_NAME, MULTI_FAULT_CASES_BY_NAME, run_case
from causal_engine.intervention import ReferenceCorrector
from classifier.tagging import tag_report
from scripts import phase3_demo


def _trace_dict(result):
    trace = result[0] if isinstance(result, tuple) else result
    return trace.to_dict() if hasattr(trace, "to_dict") else trace


def _failure_type(report: dict):
    if report.get("failure_type"):
        return report["failure_type"]
    for node in report.get("nodes", []):
        if report.get("primary_root_cause") in (node.get("role"), node.get("agent_role")):
            return node.get("failure_type") or (node.get("classification") or {}).get("failure_type")
    return None


def make_stack(seed_multi: bool, tamper=None):
    cases = dict(CASES_BY_NAME, **(MULTI_FAULT_CASES_BY_NAME if seed_multi else {}))
    runs: dict[str, tuple[dict, dict]] = {}
    log: list[tuple[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _json(self, status, obj):
            data = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/api/health":
                return self._json(200, {"status": "ok"})
            self._json(404, {"detail": "not found"})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            parts = self.path.strip("/").split("/")  # api, runs[, id, action]
            if parts == ["api", "runs"]:
                name = body["test_case_name"]
                log.append(("create", name))
                if name not in cases:
                    return self._json(422, {"detail": f"unknown test_case_name: {name!r}"})
                trace = _trace_dict(run_case(cases[name]))
                run_id = str(uuid.uuid4())
                runs[run_id] = (cases[name], trace)
                correct = name.startswith("golden")
                return self._json(201, {"run_id": run_id, "is_correct": correct, "nodes": trace["nodes"]})
            run_id, action = parts[2], parts[3]
            case, trace = runs[run_id]
            log.append((action, case["name"]))
            if action == "replay":
                assert body == {"corrector": "reference"}
                report = score_trace(trace, ReferenceCorrector(), case)
                tag_report(report, trace)
                d = report.to_dict()
                batch = {"replay_batch_id": str(uuid.uuid4()), "verdict": d["verdict"],
                         "root_causes": d["root_causes"], "failure_type": _failure_type(d)}
                if tamper:
                    batch = tamper(case["name"], batch)
                return self._json(201, batch)
            assert body["generator"] == "template" and body["replay_batch_id"]
            return self._json(201, {"text": "explanation", "claims": [{}]})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}", log


@pytest.fixture
def stack():
    servers = []

    def start(**kwargs):
        server, base, log = make_stack(**kwargs)
        servers.append(server)
        return base, log

    yield start
    for s in servers:
        s.shutdown()


def test_prepares_the_demo_and_every_case_matches_ground_truth(stack, capsys):
    base, log = stack(seed_multi=True)
    assert phase3_demo.main(["--dashboard-url", base, "--rehearse"]) == 0
    out = capsys.readouterr().out
    assert "All 7 prepared runs match their ground truth." in out
    for line in ("golden-3", "not_failed",
                 "injected-hallucinated-tool-arg-1", "hallucinated_tool_arg",
                 "injected-schema-mismatch-1", "schema_mismatch",
                 "injected-context-truncation-1", "context_truncation",
                 "injected-multi-fault-1", "joint_cause", "retriever + critic",
                 "rehearsal of the live step"):
        assert line in out
    # the hero is created last and never replayed, so it is the newest run in the list
    assert log[-1] == ("create", "injected-stale-retrieval-1")
    assert [a for a, n in log if n == "injected-stale-retrieval-1"] == ["create", "replay", "explain", "create"]
    assert "WALK-THROUGH" in out and "Replay with fix" in out and "Two faults at once" in out


def test_skips_the_unseeded_multi_fault_case(stack, capsys):
    base, _ = stack(seed_multi=False)
    assert phase3_demo.main(["--dashboard-url", base]) == 0
    out = capsys.readouterr().out
    assert "SKIP  injected-multi-fault-1" in out and "--include-multi" in out
    assert "Two faults at once" not in out and "All 5 prepared runs" in out


def test_hero_only_creates_one_unreplayed_run(stack, capsys):
    base, log = stack(seed_multi=False)
    assert phase3_demo.main(["--dashboard-url", base, "--hero-only"]) == 0
    assert log == [("create", "injected-stale-retrieval-1")]
    assert "Hero run (replay it live)" in capsys.readouterr().out


def test_a_wrong_outcome_fails_the_demo(stack, capsys):
    def tamper(name, batch):
        return dict(batch, failure_type="schema_mismatch") if name == "injected-context-truncation-1" else batch

    base, _ = stack(seed_multi=False, tamper=tamper)
    assert phase3_demo.main(["--dashboard-url", base]) == 1
    captured = capsys.readouterr()
    assert "FAIL  injected-context-truncation-1" in captured.out
    assert "failure type 'schema_mismatch', expected 'context_truncation'" in captured.err


def test_an_unreachable_stack_exits_2(capsys):
    assert phase3_demo.main(["--dashboard-url", "http://127.0.0.1:9", "--wait", "1"]) == 2
    assert "not ready" in capsys.readouterr().err
