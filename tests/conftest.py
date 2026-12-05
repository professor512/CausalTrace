"""
Shared DB fixtures for tests that need a real Postgres (CT-1.3.2+).

    engine      session-scoped. Connects to DATABASE_URL, applies the schema
                (api.db.init_db.apply_schema: schema.sql + schema_phase2.sql,
                idempotent), and SKIPS every test that uses it if Postgres
                isn't reachable. Run with `pytest -rs` to see why.

    db_session  function-scoped. Everything a test writes happens inside a
                transaction that is ROLLED BACK at the end.
"""
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from api.db.init_db import apply_schema
from api.db.session import get_database_url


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

    apply_schema(eng)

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