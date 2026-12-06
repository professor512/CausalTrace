"""
Three ways to drive "create a run -> replay it -> read stored blame scores"
with one interface, so the Phase 2 validation sweep (CT-2.5.1) and the
milestone demo (CT-2.5.3) run unchanged against any of them:

    HttpBackend(url, key)   the real API (POST /runs, POST /runs/{id}/replay, ...)
    ServiceBackend(session) in-process: api.replay_service + Postgres, no HTTP
    InMemoryBackend()       no database, no API: the engine only (rehearsal / CI)

Every backend returns the API's response shapes: `create_run` -> a RunDetail
subset, `replay` -> ReplayBatchDetail, `list_replays` -> ReplayBatchList.
HttpBackend uses only the standard library (urllib), so it needs no extra
dependency.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "agents")):
    if p not in sys.path:
        sys.path.insert(0, p)

from causal_engine.cases import CASES, MULTI_FAULT_CASES  # noqa: E402

ALL_CASES = {c["name"]: c for c in CASES + MULTI_FAULT_CASES}


class BackendError(RuntimeError):
    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


def default_api_key() -> Optional[str]:
    """CAUSALTRACE_API_KEY, else the first key in API_KEYS (.env)."""
    try:
        from dotenv import load_dotenv

        load_dotenv(os.path.join(ROOT, ".env"))
    except ImportError:  # pragma: no cover
        pass
    if os.environ.get("CAUSALTRACE_API_KEY"):
        return os.environ["CAUSALTRACE_API_KEY"]
    for entry in os.environ.get("API_KEYS", "").split(","):
        name, sep, key = entry.strip().partition(":")
        if entry.strip():
            return key if sep else name
    return None


def detail_from_report(report, *, run_id: str, test_case_name: Optional[str], replay_batch_id: str,
                       created_by: str, started_at: datetime, completed_at: datetime) -> dict:
    """A BlameReport in the ReplayBatchDetail shape (what load_replay_batch returns)."""
    d = json.loads(json.dumps(report.to_dict()))
    model = next((n["model_used"] for n in d["nodes"] if n.get("model_used")), None)
    return {
        "replay_batch_id": replay_batch_id, "run_id": run_id, "test_case_name": test_case_name,
        "corrector": d["corrector"], "model_used": model, "trials_per_node": d["trials_per_node"],
        "verdict": d["verdict"], "original_correct": d["original_correct"],
        "primary_root_cause": d["primary_root_cause"], "root_causes": d["root_causes"],
        "created_by": created_by, "started_at": started_at.isoformat(),
        "completed_at": completed_at.isoformat(),
        "duration_ms": int((completed_at - started_at).total_seconds() * 1000),
        "nodes": [{**n, "replay_id": None} for n in d["nodes"]],
        "contributors": d["contributors"], "tie": d["tie"], "tie_break": d["tie_break"],
        "joint": d["joint"], "cost": d["cost"], "suppressed_side_effects": d["suppressed_side_effects"],
    }


# ---------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------
Transport = Callable[[str, str, dict, Optional[bytes], float], tuple]


def _urllib_transport(method, url, headers, body, timeout):
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except urllib.error.URLError as exc:
        raise BackendError(f"cannot reach the API at {url}: {exc.reason} "
                           "(is it running? docker compose up -d)") from exc


class HttpBackend:
    name = "api"

    def __init__(self, base_url: str = "http://localhost:8000", api_key: Optional[str] = None,
                 timeout: float = 900.0, transport: Optional[Transport] = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key if api_key is not None else default_api_key()
        self.timeout = timeout
        self.transport = transport or _urllib_transport

    def _call(self, method: str, path: str, body: Optional[dict] = None) -> Any:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        status, raw = self.transport(method, self.base_url + path, headers, data, self.timeout)
        try:
            payload = json.loads(raw or b"null")
        except ValueError:
            payload = raw.decode(errors="replace") if isinstance(raw, bytes) else raw
        if status >= 400:
            detail = payload.get("detail") if isinstance(payload, dict) else payload
            hint = ""
            if status == 401:
                hint = (" (the key must match API_KEYS inside the API container: "
                        "docker compose exec api printenv API_KEYS)")
            raise BackendError(f"{method} {path} -> {status}: {detail}{hint}", status)
        return payload

    def health(self) -> dict:
        return self._call("GET", "/health")

    def create_run(self, test_case_name: str) -> dict:
        return self._call("POST", "/runs", {"test_case_name": test_case_name})

    def replay(self, run_id: str, *, corrector: str = "reference", trials: int = 1,
               joint_fallback: bool = True) -> dict:
        return self._call("POST", f"/runs/{run_id}/replay",
                          {"corrector": corrector, "trials": trials, "joint_fallback": joint_fallback})

    def list_replays(self, run_id: str) -> dict:
        return self._call("GET", f"/runs/{run_id}/replays")

    def get_replay(self, run_id: str, replay_batch_id: str) -> dict:
        return self._call("GET", f"/runs/{run_id}/replays/{replay_batch_id}")


# ---------------------------------------------------------------------
# In-process, with Postgres (no HTTP)
# ---------------------------------------------------------------------
class ServiceBackend:
    name = "db"

    def __init__(self, session, *, rpm: float = 0, created_by: str = "phase2"):
        self.session, self.rpm, self.created_by = session, rpm, created_by

    def health(self) -> dict:
        from sqlalchemy import text

        self.session.execute(text("SELECT 1"))
        return {"status": "ok", "service": "postgres (in-process)"}

    def ensure_seeded(self, include_multi: bool = False) -> None:
        from api.db.seed import seed_test_cases

        seed_test_cases(self.session)
        if include_multi:
            seed_test_cases(self.session, cases=MULTI_FAULT_CASES)

    def create_run(self, test_case_name: str) -> dict:
        from api.db.models import Run
        from api.replay_service import ReplayRequestError, create_run_from_case

        try:
            run_id = create_run_from_case(self.session, test_case_name, created_by=self.created_by)
        except ReplayRequestError as exc:
            raise BackendError(str(exc), 422) from exc
        run = self.session.get(Run, run_id)
        return {"run_id": run_id, "is_correct": run.is_correct, "final_output": run.final_output,
                "test_case_name": test_case_name}

    def replay(self, run_id: str, *, corrector: str = "reference", trials: int = 1,
               joint_fallback: bool = True) -> dict:
        from api.db.replay_store import load_replay_batch
        from api.replay_service import ReplayRequestError, replay_run

        try:
            out = replay_run(self.session, run_id, corrector=corrector, trials=trials,
                             joint_fallback=joint_fallback, rpm=self.rpm, created_by=self.created_by)
        except ReplayRequestError as exc:
            raise BackendError(str(exc), 422) from exc
        self.session.flush()
        return load_replay_batch(self.session, run_id, out.replay_batch_id)

    def list_replays(self, run_id: str) -> dict:
        from api.db.replay_store import list_replay_batches

        items, total = list_replay_batches(self.session, run_id)
        return {"items": items, "total": total}


# ---------------------------------------------------------------------
# In memory (no database, no API)
# ---------------------------------------------------------------------
class InMemoryBackend:
    name = "offline"

    def __init__(self, *, rpm: float = 0, llm_client: Any = None):
        self.rpm, self.llm_client = rpm, llm_client
        self.runs: dict = {}
        self.batches: dict = {}

    def health(self) -> dict:
        return {"status": "ok", "service": "in-memory engine (no API, no database)"}

    def create_run(self, test_case_name: str) -> dict:
        from causal_engine.cases import run_case

        case = ALL_CASES.get(test_case_name)
        if case is None:
            raise BackendError(f"unknown test case {test_case_name!r}", 422)
        trace, run, ok = run_case(case)
        self.runs[trace.run_id] = (case, trace)
        return {"run_id": trace.run_id, "is_correct": ok, "final_output": run.final_output,
                "test_case_name": test_case_name}

    def _corrector(self, name: str):
        from causal_engine.intervention import ReferenceCorrector

        if name == "reference":
            return ReferenceCorrector()
        if name == "llm":
            from causal_engine.llm_corrector import LLMCorrector

            client = self.llm_client
            if client is None:
                try:
                    from api.config.llm_client import client
                except Exception as exc:  # noqa: BLE001
                    raise BackendError(f"LLM unavailable: {exc}", 503) from exc
            return LLMCorrector(client, min_interval_s=60.0 / self.rpm if self.rpm else 0.0)
        raise BackendError(f"unknown corrector {name!r}", 422)

    def replay(self, run_id: str, *, corrector: str = "reference", trials: int = 1,
               joint_fallback: bool = True) -> dict:
        from causal_engine.blame import score_trace

        if run_id not in self.runs:
            raise BackendError(f"no run with run_id {run_id}", 404)
        case, trace = self.runs[run_id]
        started = datetime.now(timezone.utc)
        report = score_trace(trace, self._corrector(corrector), case, trials=trials,
                             joint_fallback=joint_fallback)
        detail = detail_from_report(
            report, run_id=run_id, test_case_name=case["name"], replay_batch_id=str(uuid.uuid4()),
            created_by="offline", started_at=started, completed_at=datetime.now(timezone.utc),
        )
        self.batches.setdefault(run_id, []).insert(0, detail)
        return detail

    def list_replays(self, run_id: str) -> dict:
        items = [{k: v for k, v in b.items() if k not in ("nodes", "contributors", "tie", "tie_break",
                                                         "joint", "cost", "suppressed_side_effects")}
                 for b in self.batches.get(run_id, [])]
        return {"items": items, "total": len(items)}
