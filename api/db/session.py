"""
Engine / session helpers — CausalTrace (CT-1.3.2)

Connection string comes from the DATABASE_URL environment variable
(loaded from the repo-root `.env` if present; real env vars win).

    * Inside docker-compose the api container already gets
      DATABASE_URL=postgresql://...@postgres:5432/... (service name host).
    * From your Windows machine (scripts, tests) put this in your local
      `.env` (gitignored):
          DATABASE_URL=postgresql+psycopg2://causaltrace:causaltrace@127.0.0.1:5433/causaltrace
      Use port 5433 if you run a docker-compose.override.yml (see
      docs/DOCKER_GUIDE.md §7), otherwise 5432.
"""
import os
from contextlib import contextmanager
from typing import Iterator, Optional

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

load_dotenv()

DEFAULT_DATABASE_URL = (
    "postgresql+psycopg2://causaltrace:causaltrace@127.0.0.1:5432/causaltrace"
)

_engine: Optional[Engine] = None


def get_database_url() -> str:
    return os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL


def get_engine() -> Engine:
    """Create the process-wide engine lazily (so importing this module never
    opens a connection)."""
    global _engine
    if _engine is None:
        _engine = create_engine(get_database_url(), pool_pre_ping=True)
    return _engine


@contextmanager
def session_scope() -> Iterator[Session]:
    """Commit on success, roll back on any exception, always close."""
    session = Session(get_engine(), expire_on_commit=False)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
