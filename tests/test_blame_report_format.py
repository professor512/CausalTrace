"""CT-2.4 offline pieces: the CLI's text table, the API response schemas
against real BlameReports, and the counterfactual final answer on each node.
No Postgres, no FastAPI app, no API key."""
import json
import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from api.schemas import NodeBlameOut, ReplayBatchDetail, ReplayCreate
from causal_engine.blame import score_trace
from causal_engine.cases import CASES, CASES_BY_NAME, MULTI_FAULT_CASES, run_case
from causal_engine.intervention import CorrectionError, ReferenceCorrector
from causal_engine.report_format import format_blame_report


def _report(case, corrector=None):
    trace, run, _ = run_case(case)
    return score_trace(trace, corrector or ReferenceCorrector(), case), run


# ---------------------------------------------------------------------
# counterfactual final answer per node (stored for actual-vs-corrected)
# ---------------------------------------------------------------------
def test_replayed_final_output_is_recorded_per_node():
    report, run = _report(CASES_BY_NAME["injected-stale-retrieval-1"])
    retr = report.node("retriever")
    assert retr.replayed_final_output["response_text"] == "No, outside the return window"
    for n in report.nodes:  # identity corrections: the original answer
        if n.agent_role != "retriever":
            assert n.replayed_final_output == run.final_output


def test_failed_correction_has_no_replayed_output():
    class Fail:
        strategy = "manual"

        def correct(self, node, trace=None):
            raise CorrectionError("nope")

    report, _ = _report(CASES_BY_NAME["injected-stale-retrieval-1"], Fail())
    assert all(n.replayed_final_output is None for n in report.nodes)


# ---------------------------------------------------------------------
# CLI table (CT-2.4.1)
# ---------------------------------------------------------------------
def test_table_marks_the_root_cause_and_bars():
    report, _ = _report(CASES_BY_NAME["injected-stale-retrieval-1"])
    text = format_blame_report(report)
    assert "Verdict: ROOT CAUSE -> retriever" in text
    line = next(ln for ln in text.splitlines() if ln.strip().startswith("retriever"))
    assert "100.0%" in line and "#" * 20 in line and "<- root cause" in line
    assert "suppressed side effects: 0" in text


def test_table_for_joint_tie_and_correct_runs():
    joint, _ = _report(MULTI_FAULT_CASES[0])
    assert "JOINT CAUSE" in format_blame_report(joint) and "retriever + critic" in format_blame_report(joint)
    golden, _ = _report(CASES_BY_NAME["golden-2"])
    assert "NOT FAILED" in format_blame_report(golden)


def test_table_accepts_dicts_and_shows_batch_and_errors():
    report, _ = _report(CASES_BY_NAME["injected-stale-retrieval-1"])
    d = report.to_dict()
    d["replay_batch_id"] = "b-123"
    d["nodes"][3]["errors"] = ["scripted failure"]
    d["nodes"][3]["correction_failed"] = True
    text = format_blame_report(json.loads(json.dumps(d, default=str)))
    assert "Replay batch b-123" in text
    assert "critic: scripted failure" in text and "(correction failed)" in text


# ---------------------------------------------------------------------
# API schemas (CT-2.4.3) — request validation and response shape
# ---------------------------------------------------------------------
def test_replay_request_defaults_and_validation():
    assert ReplayCreate().model_dump() == {
        "corrector": "reference", "trials": 1, "test_case_name": None, "joint_fallback": True,
        "classify": True}  # CT-3.1.7
    assert ReplayCreate(corrector="llm", trials=5).trials == 5
    for bad in ({"trials": 0}, {"trials": 6}, {"corrector": "manual"}, {"unknown": 1},
                {"test_case_name": "   "}):
        with pytest.raises(ValidationError):
            ReplayCreate.model_validate(bad)


def _as_stored_batch(report):
    """What api.db.replay_store.load_replay_batch returns, built offline."""
    d = json.loads(json.dumps(report.to_dict(), default=str))
    now = datetime.now(timezone.utc)
    return {
        "replay_batch_id": str(uuid.uuid4()), "run_id": d["run_id"], "test_case_name": d["test_case_name"],
        "corrector": d["corrector"], "model_used": "reference:clean_rerun",
        "trials_per_node": d["trials_per_node"], "verdict": d["verdict"],
        "original_correct": d["original_correct"], "primary_root_cause": d["primary_root_cause"],
        "root_causes": d["root_causes"], "created_by": "tester", "started_at": now,
        "completed_at": now, "duration_ms": 5,
        "nodes": [{**n, "replay_id": None} for n in d["nodes"]],
        "contributors": d["contributors"], "tie": d["tie"], "tie_break": d["tie_break"],
        "joint": d["joint"], "cost": d["cost"], "suppressed_side_effects": d["suppressed_side_effects"],
    }


@pytest.mark.parametrize("case", CASES + MULTI_FAULT_CASES, ids=[c["name"] for c in CASES + MULTI_FAULT_CASES])
def test_every_report_fits_the_response_schema(case):
    report, _ = _report(case)
    detail = ReplayBatchDetail.model_validate(_as_stored_batch(report))
    assert [n.agent_role for n in detail.nodes] == [n.agent_role for n in report.nodes]
    assert detail.verdict == report.verdict


def test_node_schema_covers_every_node_field():
    report, _ = _report(CASES_BY_NAME["injected-stale-retrieval-1"])
    produced = set(report.nodes[0].to_dict())
    assert produced <= set(NodeBlameOut.model_fields), produced - set(NodeBlameOut.model_fields)


@pytest.mark.parametrize("case", CASES + MULTI_FAULT_CASES, ids=[c["name"] for c in CASES + MULTI_FAULT_CASES])
def test_report_is_plain_json_for_the_jsonb_column(case):
    """replay_batches.report is JSONB written with the stdlib encoder: no default=str."""
    report, _ = _report(case)
    assert json.loads(json.dumps(report.to_dict()))["verdict"] == report.verdict
