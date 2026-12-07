"""CausalTrace API (CT-1.4.*). Endpoints live in api/routes/."""
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from api.db.init_db import init_db
from api.routes.runs import router as runs_router
from api.routes.test_cases import router as test_cases_router

log = logging.getLogger("causaltrace.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # CT-1.7.4 (F5): idempotent schema apply + seed. AUTO_INIT_SCHEMA=0 skips it.
    if os.environ.get("AUTO_INIT_SCHEMA", "1").strip().lower() not in ("0", "false", "no", "off"):
        seeded = init_db()
        log.info("schema applied; %d test cases seeded", seeded)
    yield


app = FastAPI(title="CausalTrace API", version="0.1.0", lifespan=lifespan)


@app.get("/health")
def health():
    """Liveness check (CT-1.4.1). Deliberately unauthenticated."""
    return {"status": "ok", "service": "causaltrace-api"}


app.include_router(runs_router)
app.include_router(test_cases_router)