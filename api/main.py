"""
CausalTrace API — stub entrypoint (CT-0.2.6)

This is intentionally minimal. It exists only to prove the Docker plumbing
works: the api container builds, starts, and can respond to a request.
Real endpoints (POST /runs, GET /runs, etc.) get built in Phase 1 (CT-1.4.*).
"""
from fastapi import FastAPI

app = FastAPI(title="CausalTrace API", version="0.0.1")


@app.get("/health")
def health():
    return {"status": "ok", "service": "causaltrace-api"}
