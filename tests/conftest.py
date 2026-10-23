"""
Shared DB fixtures for tests that need a real Postgres (CT-1.3.2+).

    engine      session-scoped. Connects to DATABASE_URL (see
                api/db/session.py), applies api/db/schema.sql (idempotent),
                and SKIPS every test that uses it if Postgres isn't
                reachable (e.g. in CI, which has no database yet). Run with
                `pytest -rs` to see why tests were skipped.

    db_session  function-scoped. Everything a test writes happens inside a
                transaction that is ROLLED BACK at the end, so tests never
                leave rows behind in your dev database.
"""
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from api.db.session import get_database_url

SCHEMA_SQL = Path(__file__).resolve().parents[1] / "api" / "db" / "schema.sql"


@pytest.fixture(scope="session")
def engine():
    eng = create_engine(get_database_url(), connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except OperationalError as exc:
        reason = str(exc.orig).strip().splitlines()[0] if exc.orig else "connection failed"
        url = eng.url.render_as_string(hide_password=True)
        eng.dispose()
        pytest.skip(f"Postgres not reachable at {url}: {reason}")

    # schema.sql contains its own BEGIN/COMMIT, so run it in AUTOCOMMIT mode.
    with eng.connect() as conn:
        conn = conn.execution_options(isolation_level="AUTOCOMMIT")
        conn.exec_driver_sql(SCHEMA_SQL.read_text(encoding="utf-8"))

    yield eng
    eng.dispose()


@pytest.fixture()
def db_session(engine):
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()
