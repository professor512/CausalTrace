"""FastAPI dependencies. Tests override `get_session` with a rolled-back session."""
from typing import Iterator

from sqlalchemy.orm import Session

from api.db.session import get_engine


def get_session() -> Iterator[Session]:
    session = Session(get_engine(), expire_on_commit=False)
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()