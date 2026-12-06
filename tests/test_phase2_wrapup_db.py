"""CT-2.5.1 / 2.5.3 against Postgres: the full sweep through the service
layer and through the FastAPI app (HTTP backend over TestClient), plus the
demo over the API. Uses the rolled-back `db_session`; skipped without
Postgres (run with `pytest -rs`)."""
import os
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import phase2_demo  # noqa: E402
import phase2_validation  # noqa: E402
from phase2_backends import HttpBackend, ServiceBackend  # noqa: E402

from api.db.models import ReplayBatch, ReplayResult  # noqa: E402
from api.deps import get_session  # noqa: E402
from api.main import app  # noqa: E402
from causal_engine.cases import CASES, MULTI_FAULT_CASES  # noqa: E402

KEY = "test-secret"
EVERY = CASES + MULTI_FAULT_CASES


@pytest.fixture
def service(db_session):
    backend = ServiceBackend(db_session, created_by="tester")
    backend.ensure_seeded(include_multi=True)
    return backend


@pytest.fixture
def http(service, db_session, monkeypatch):
    """HttpBackend whose transport is the FastAPI TestClient (same session)."""
    monkeypatch.setenv("API_KEYS", f"tester:{KEY}")
    app.dependency_overrides[get_session] = lambda: db_session
    tc = TestClient(app)

    def transport(method, url, headers, body, timeout):
        resp = tc.request(method, url.replace("http://testserver", ""), headers=headers, content=body)
        return resp.status_code, resp.content

    yield HttpBackend("http://testserver", api_key=KEY, transport=transport)
    app.dependency_overrides.clear()


def _check(results):
    assert all(r["passed"] for r in results), [(r["case"], r["problems"]) for r in results if not r["passed"]]
    s = phase2_validation.summarize(results)
    assert (s["top1_correct"], s["false_positives"], s["multi_correct"]) == (4, 0, 1)


def test_full_sweep_through_the_service_layer(service, db_session):
    results = phase2_validation.run_sweep(service, EVERY, log=lambda *_: None)
    _check(results)
    batch_ids = [r["replay_batch_id"] for r in results]
    stored = db_session.scalar(select(func.count()).select_from(ReplayBatch)
                               .where(ReplayBatch.replay_batch_id.in_(batch_ids)))
    assert stored == len(EVERY)
    rows = db_session.scalar(select(func.count()).select_from(ReplayResult)
                             .where(ReplayResult.replay_batch_id.in_(batch_ids)))
    assert rows == sum(len(r["blame"]) for r in results)  # one row per tested agent


def test_full_sweep_through_the_api(http):
    results = phase2_validation.run_sweep(http, EVERY, log=lambda *_: None)
    _check(results)
    assert {r["verdict"] for r in results} == {"not_failed", "root_cause", "joint_cause"}


def test_demo_over_the_api(http, capsys):
    assert phase2_demo.run_demo(http, "injected-context-truncation-1") is True
    out = capsys.readouterr().out
    assert "Verdict: ROOT CAUSE -> critic" in out
    assert "1 replay(s) for run" in out and "Stored in Postgres" in out
