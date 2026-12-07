"""End-to-end smoke test of the Docker stack (CT-3.6.2).

Run it after `docker compose up -d --build` on a fresh clone. It talks to the
stack only from the outside, the way a browser does, and checks that:

  1. the dashboard (nginx) serves the app, its assets, and client-side routes;
  2. nginx proxies /api/* to the API and adds the API key itself;
  3. the API still rejects calls without a key when reached directly;
  4. the schema was applied and the test cases seeded at startup (a run can be
     created from a seed case);
  5. the causal engine works in the container: a reference replay blames the
     retriever for the stale-retrieval case, and the classifier tags it;
  6. a template explanation can be generated for that replay;
  7. (CT-4.5.3) the dashboard's key never reaches the browser: it is not in
     index.html or any built asset (nginx adds it server-side).

Needs no API key, no Gemini key and no Python packages (stdlib only), so it
runs the same on Windows, macOS, Linux and in CI. It creates one run (with
one replay and one explanation) in the database; the URL to open it in the
dashboard is printed at the end.

    python scripts/smoke_stack.py
    python scripts/smoke_stack.py --dashboard-url http://localhost:8080 --api-url http://localhost:8000

Exit code 0 = every check passed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Optional

CASE = "injected-stale-retrieval-1"
EXPECTED_ROOT = "retriever"


class SmokeFailure(Exception):
    pass


def request(method: str, url: str, body: Optional[dict] = None, timeout: float = 30.0,
            headers: Optional[dict] = None) -> tuple[int, str, str]:
    """(status, content-type, text). HTTP errors are returned, not raised."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=dict(headers or {}))
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        return err.code, err.headers.get("Content-Type", ""), err.read().decode("utf-8", "replace")


def json_of(text: str, what: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as exc:
        raise SmokeFailure(f"{what}: response is not JSON: {text[:200]!r}") from exc


def expect(cond: bool, message: str) -> None:
    if not cond:
        raise SmokeFailure(message)


def wait_for(url: str, timeout_s: float) -> None:
    deadline = time.monotonic() + timeout_s
    last = "no response"
    while time.monotonic() < deadline:
        try:
            status, _, text = request("GET", url, timeout=5)
            if status == 200:
                return
            last = f"HTTP {status}: {text[:120]!r}"
        except (urllib.error.URLError, OSError) as exc:
            last = str(exc)
        time.sleep(3)
    raise SmokeFailure(f"{url} not ready after {timeout_s:.0f}s (last: {last}). "
                       "Check `docker compose ps` and `docker compose logs api dashboard`.")


def run(dashboard: str, api: Optional[str], wait_s: float, secret: str = "") -> str:
    checks: list[str] = []

    def ok(message: str) -> None:
        checks.append(message)
        print(f"  PASS  {message}", flush=True)

    print(f"Waiting for {dashboard}/api/health (up to {wait_s:.0f}s)...", flush=True)
    wait_for(f"{dashboard}/api/health", wait_s)

    # 1. the app, its assets, client-side routes
    status, ctype, html = request("GET", f"{dashboard}/")
    expect(status == 200 and "text/html" in ctype and 'id="root"' in html,
           f"GET / should serve the dashboard's index.html (got {status} {ctype})")
    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', html)
    expect(any(a.endswith(".js") for a in assets), "index.html references no /assets/*.js bundle")
    served = [html]
    for asset in assets:
        status, ctype, body = request("GET", f"{dashboard}{asset}")
        expect(status == 200, f"GET {asset} -> {status}")
        served.append(body)
    ok(f"dashboard serves index.html and its {len(assets)} built assets")
    if secret:  # 7. CT-4.5.3: the key stays on the server
        leaks = [name for name, body in zip(["index.html", *assets], served) if secret in body]
        expect(not leaks, f"the dashboard API key is in what the browser downloads: {leaks}")
        ok("the dashboard's API key is in none of the files the browser downloads")

    status, ctype, text = request("GET", f"{dashboard}/runs/00000000-0000-0000-0000-000000000000/agents/planner")
    expect(status == 200 and 'id="root"' in text,
           f"a client-side route should fall back to index.html (got {status})")
    ok("client-side routes (/runs/:id/agents/:role) fall back to the app")

    # 2. proxy + key injection
    status, _, text = request("GET", f"{dashboard}/api/health")
    expect(status == 200 and json_of(text, "health").get("status") == "ok", f"/api/health -> {status} {text[:120]}")
    status, _, text = request("GET", f"{dashboard}/api/runs?limit=1")
    expect(status == 200, f"GET /api/runs without a key should succeed through nginx (got {status}: {text[:200]}). "
           "DASHBOARD_API_KEY must be one of the keys in API_KEYS.")
    expect("items" in json_of(text, "runs"), "GET /api/runs: no 'items' in the response")
    ok("nginx proxies /api/* to the API and adds the API key")

    # 3. the API itself still requires a key
    if api:
        status, _, text = request("GET", f"{api}/runs?limit=1")
        expect(status == 401, f"GET {api}/runs without a key should be 401 (got {status}: {text[:120]})")
        ok("the API rejects calls without a key when reached directly (401)")

    # 4. seeded test cases
    status, _, text = request("POST", f"{dashboard}/api/runs", {"test_case_name": CASE}, timeout=120)
    expect(status == 201, f"POST /api/runs from seed case {CASE} -> {status}: {text[:300]} "
           "(were the test cases seeded? AUTO_INIT_SCHEMA must not be 0)")
    run_ = json_of(text, "create run")
    run_id = run_["run_id"]
    expect(run_.get("is_correct") is False, f"the {CASE} run should be incorrect (is_correct={run_.get('is_correct')})")
    expect(len(run_.get("nodes") or []) >= 4, "the run should have at least 4 agent nodes")
    ok(f"schema applied and cases seeded: run {run_id} created from {CASE} ({len(run_['nodes'])} agents, wrong answer)")

    # 5. counterfactual replay + classifier
    started = time.monotonic()
    status, _, text = request("POST", f"{dashboard}/api/runs/{run_id}/replay", {"corrector": "reference"}, timeout=600)
    expect(status == 201, f"POST /api/runs/{run_id}/replay -> {status}: {text[:300]}")
    batch = json_of(text, "replay")
    expect(batch.get("verdict") == "root_cause" and batch.get("primary_root_cause") == EXPECTED_ROOT,
           f"expected root_cause / {EXPECTED_ROOT}, got {batch.get('verdict')} / {batch.get('primary_root_cause')}")
    expect(bool(batch.get("failure_type")), "the classifier did not tag the root cause with a failure type")
    ok(f"replay blames the {EXPECTED_ROOT} (failure type: {batch['failure_type']}, "
       f"{time.monotonic() - started:.1f}s)")

    # 6. explanation
    status, _, text = request("POST", f"{dashboard}/api/runs/{run_id}/explain",
                              {"replay_batch_id": batch["replay_batch_id"], "generator": "template"}, timeout=120)
    expect(status == 201, f"POST /api/runs/{run_id}/explain -> {status}: {text[:300]}")
    explanation = json_of(text, "explain")
    expect(bool(explanation.get("text")) and bool(explanation.get("claims")), "the explanation is empty")
    ok(f"template explanation generated ({len(explanation['claims'])} sentences)")

    print(f"\nALL {len(checks)} CHECKS PASSED", flush=True)
    url = f"{dashboard}/runs/{run_id}"
    print(f"Open it in the dashboard: {url}")
    return url


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dashboard-url", default="http://localhost:8080")
    parser.add_argument("--api-url", default="http://localhost:8000",
                        help="the API's published port, to check it still requires a key")
    parser.add_argument("--no-direct-api", action="store_true", help="skip the direct-API 401 check")
    parser.add_argument("--wait", type=float, default=240, help="seconds to wait for the stack to come up")
    parser.add_argument("--secret", default=os.environ.get("DASHBOARD_API_KEY", "dev-secret-change-me"),
                        help="the dashboard's API key, checked to be absent from the served files "
                             "(default: $DASHBOARD_API_KEY, else the compose default)")
    args = parser.parse_args(argv)
    try:
        run(args.dashboard_url.rstrip("/"), None if args.no_direct_api else args.api_url.rstrip("/"), args.wait,
            secret=args.secret)
    except SmokeFailure as exc:
        print(f"\nFAIL  {exc}", file=sys.stderr)
        return 1
    except (urllib.error.URLError, OSError) as exc:
        print(f"\nFAIL  could not reach the stack: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
