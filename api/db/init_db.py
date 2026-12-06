"""
Schema auto-init (CT-1.7.4, review finding F5, option b).

`apply_schema(engine)` runs schema.sql, schema_phase2.sql, then
schema_phase3.sql (all idempotent) under a Postgres advisory lock, so two API workers starting at
once cannot race. `init_db()` also seeds the 9 seed test cases.
Called from the FastAPI lifespan (api/main.py); set AUTO_INIT_SCHEMA=0 to skip.
"""
from pathlib import Path
from typing import Optional

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from api.db.seed import seed_test_cases
from api.db.session import get_engine

SCHEMA_DIR = Path(__file__).resolve().parent
SCHEMA_FILES = ("schema.sql", "schema_phase2.sql", "schema_phase3.sql")  # order matters
_ADVISORY_LOCK_KEY = 727_270_001


def apply_schema(engine: Engine) -> None:
    # The .sql files contain their own BEGIN/COMMIT, so use AUTOCOMMIT.
    with engine.connect() as conn:
        conn = conn.execution_options(isolation_level="AUTOCOMMIT")
        conn.exec_driver_sql(f"SELECT pg_advisory_lock({_ADVISORY_LOCK_KEY})")
        try:
            for name in SCHEMA_FILES:
                conn.exec_driver_sql((SCHEMA_DIR / name).read_text(encoding="utf-8"))
        finally:
            conn.exec_driver_sql(f"SELECT pg_advisory_unlock({_ADVISORY_LOCK_KEY})")


def init_db(engine: Optional[Engine] = None) -> int:
    """Apply the schema and seed test cases. Returns the number of seeded cases."""
    engine = engine or get_engine()
    apply_schema(engine)
    with Session(engine, expire_on_commit=False) as session:
        seeded = seed_test_cases(session)
        session.commit()
    return len(seeded)