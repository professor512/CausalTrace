"""CT-1.7.4 — schema auto-init (F5)."""
from fastapi.testclient import TestClient
from sqlalchemy import inspect

import api.main as main_module
from api.db.init_db import apply_schema
from api.main import app


def test_apply_schema_is_idempotent_and_creates_all_tables(engine):
    apply_schema(engine)
    apply_schema(engine)
    names = set(inspect(engine).get_table_names())
    assert {"runs", "nodes", "edges", "test_cases", "replay_results", "replay_batches",
            "classification_results", "explanations"} <= names


def test_lifespan_runs_init_db_when_enabled(monkeypatch):
    calls = []
    monkeypatch.setattr(main_module, "init_db", lambda: calls.append(1) or 9)
    monkeypatch.setenv("AUTO_INIT_SCHEMA", "1")
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
    assert calls == [1]


def test_lifespan_skips_init_db_when_disabled(monkeypatch):
    calls = []
    monkeypatch.setattr(main_module, "init_db", lambda: calls.append(1) or 9)
    monkeypatch.setenv("AUTO_INIT_SCHEMA", "0")
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
    assert calls == []