"""CausalTrace API (CT-1.4.*). Endpoints live in api/routes/."""
from fastapi import FastAPI

from api.routes.runs import router as runs_router

app = FastAPI(title="CausalTrace API", version="0.1.0")


@app.get("/health")
def health():
    """Liveness check (CT-1.4.1). Deliberately unauthenticated."""
    return {"status": "ok", "service": "causaltrace-api"}


app.include_router(runs_router)