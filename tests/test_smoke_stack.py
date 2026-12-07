"""scripts/smoke_stack.py against a fake stack (CT-3.6.2). The real stack is
exercised by the `Stack — docker compose smoke test` CI job; this checks the
script's own logic offline: what it requests and what it accepts/rejects."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from scripts import smoke_stack

INDEX = '<!doctype html><html><head><script type="module" src="/assets/index-abc.js"></script>' \
        '<link rel="stylesheet" href="/assets/index-abc.css"></head><body><div id="root"></div></body></html>'
RUN_ID = "11111111-2222-3333-4444-555555555555"
BATCH_ID = "99999999-8888-7777-6666-555555555555"


def make_stack(**overrides):
    """A fake dashboard+API. `overrides` replace individual responses."""
    state = {"requests": []}
    responses = {
        "index": (200, "text/html", INDEX),
        "runs_list": (200, "application/json", json.dumps({"items": [], "total": 0, "limit": 1, "offset": 0})),
        "direct_runs": (401, "application/json", json.dumps({"detail": "Missing X-API-Key header"})),
        "create": (201, "application/json", json.dumps(
            {"run_id": RUN_ID, "is_correct": False, "nodes": [{}] * 5, "edges": []})),
        "replay": (201, "application/json", json.dumps(
            {"replay_batch_id": BATCH_ID, "verdict": "root_cause", "primary_root_cause": "retriever",
             "failure_type": "stale_retrieval"})),
        "explain": (201, "application/json", json.dumps({"text": "The retriever ...", "claims": [{}, {}]})),
    }
    responses.update(overrides)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, key):
            status, ctype, body = responses[key]
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            state["requests"].append(("GET", self.path, None))
            if self.path.startswith("/direct/runs"):
                return self._send("direct_runs")
            if self.path == "/api/health":
                return self._send_json({"status": "ok"})
            if self.path.startswith("/api/runs"):
                return self._send("runs_list")
            if self.path.startswith("/assets/"):
                return self._send_json({})
            return self._send("index")

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"null")
            state["requests"].append(("POST", self.path, body))
            if self.path == "/api/runs":
                return self._send("create")
            if self.path.endswith("/replay"):
                return self._send("replay")
            if self.path.endswith("/explain"):
                return self._send("explain")
            self.send_error(404)

        def _send_json(self, obj):
            responses["_tmp"] = (200, "application/json", json.dumps(obj))
            self._send("_tmp")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    return server, base, state


@pytest.fixture
def stack():
    servers = []

    def start(**overrides):
        server, base, state = make_stack(**overrides)
        servers.append(server)
        return base, state

    yield start
    for s in servers:
        s.shutdown()


def test_passes_against_a_healthy_stack(stack, capsys):
    base, state = stack()
    assert smoke_stack.main(["--dashboard-url", base, "--api-url", f"{base}/direct", "--wait", "5"]) == 0
    out = capsys.readouterr().out
    assert "ALL 8 CHECKS PASSED" in out and f"{base}/runs/{RUN_ID}" in out
    posts = [(p, b) for m, p, b in state["requests"] if m == "POST"]
    assert posts == [
        ("/api/runs", {"test_case_name": "injected-stale-retrieval-1"}),
        (f"/api/runs/{RUN_ID}/replay", {"corrector": "reference"}),
        (f"/api/runs/{RUN_ID}/explain", {"replay_batch_id": BATCH_ID, "generator": "template"}),
    ]
    gets = {p for m, p, _ in state["requests"] if m == "GET"}
    assert {"/assets/index-abc.js", "/assets/index-abc.css"} <= gets


@pytest.mark.parametrize("override, message", [
    ({"runs_list": (401, "application/json", '{"detail": "Invalid API key"}')}, "DASHBOARD_API_KEY"),
    ({"direct_runs": (200, "application/json", '{"items": []}')}, "should be 401"),
    ({"create": (400, "application/json", '{"detail": "unknown test case"}')}, "seeded"),
    ({"replay": (201, "application/json", json.dumps(
        {"replay_batch_id": BATCH_ID, "verdict": "unattributed", "primary_root_cause": None,
         "failure_type": None}))}, "expected root_cause / retriever"),
    ({"index": (200, "text/html", "<html>nginx default page</html>")}, "index.html"),
    # CT-4.5.3: a key compiled into the bundle (here: into index.html)
    ({"index": (200, "text/html", INDEX.replace("</body>", "<script>k='dev-secret-change-me'</script></body>"))},
     "API key is in what the browser downloads"),
])
def test_fails_with_a_useful_message(stack, capsys, monkeypatch, override, message):
    monkeypatch.delenv("DASHBOARD_API_KEY", raising=False)
    base, _ = stack(**override)
    assert smoke_stack.main(["--dashboard-url", base, "--api-url", f"{base}/direct", "--wait", "5"]) == 1
    assert message in capsys.readouterr().err


def test_reports_a_stack_that_never_comes_up(capsys):
    assert smoke_stack.main(["--dashboard-url", "http://127.0.0.1:9", "--no-direct-api", "--wait", "1"]) == 1
    assert "not ready" in capsys.readouterr().err
