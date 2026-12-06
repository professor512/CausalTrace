"""CT-3.2.2 / 3.2.4 — explanation generators (LLM with fake clients, and the
template) and the human-eval kit. No database or API key needed."""
import json
from types import SimpleNamespace

import pytest

from causal_engine.blame import score_trace
from causal_engine.cases import CASES, CASES_BY_NAME, MULTI_FAULT_CASES, run_case
from causal_engine.intervention import ReferenceCorrector
from classifier.scenarios import generate_scenarios
from classifier.tagging import tag_report
from explain.facts import build_facts
from explain.format import format_explanation
from explain.generator import (
    ExplanationError,
    LLMExplainer,
    explain_report,
    template_claims,
    template_explanation,
)
from explain.guardrails import check_claims
from explain.prompt import PROMPT_VERSION


def _facts(case, **kw):
    trace, _, _ = run_case(case)
    report = score_trace(trace, ReferenceCorrector(), case, **kw)
    tag_report(report, trace)
    return build_facts(report.to_dict())


@pytest.fixture(scope="module")
def stale_facts():
    return _facts(CASES_BY_NAME["injected-stale-retrieval-1"])


GOOD_REPLY = {"sentences": [
    {"text": "The final answer was wrong, and the causal test identifies the retriever as the root cause.",
     "fields": ["original_correct", "verdict", "primary_root_cause"]},
    {"text": "Correcting only the retriever made the answer correct, giving it 100% of the blame; its failure "
             "is classified as stale retrieval.",
     "fields": ["nodes.retriever.outcome_after_intervention", "nodes.retriever.blame",
                "nodes.retriever.predicted_failure_type"]},
]}
BAD_REPLY = {"sentences": [
    {"text": "The retriever returned the 30-day policy instead of the 14-day one.", "fields": ["primary_root_cause"]},
]}


class FakeLLM:
    """Replays a scripted list of replies (dicts are JSON-encoded; exceptions are raised)."""

    def __init__(self, *replies):
        self.models = self
        self.replies = list(replies)
        self.calls = []

    def generate_content(self, *, model, contents, config=None):
        self.calls.append({"model": model, "contents": contents, "config": config})
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, Exception):
            raise r
        text = json.dumps(r) if isinstance(r, dict) else r
        usage = SimpleNamespace(prompt_token_count=100, candidates_token_count=20, total_token_count=120)
        return SimpleNamespace(text=text, usage_metadata=usage)


# ---------------------------------------------------------------------
# LLM generator
# ---------------------------------------------------------------------
def test_good_reply_is_accepted_first_try(stale_facts):
    llm = FakeLLM(GOOD_REPLY)
    exp = LLMExplainer(llm, model="m").explain(stale_facts)
    assert exp.generator == "llm" and exp.model_used == "m" and exp.prompt_version == PROMPT_VERSION
    assert exp.guardrail == {"passed": True, "attempts": 1, "violations": [], "fallback_reason": None}
    assert exp.text.startswith("The final answer was wrong")
    assert exp.referenced_fields[:3] == ["original_correct", "verdict", "primary_root_cause"]
    assert exp.token_usage["total_tokens"] == 120
    assert llm.calls[0]["config"] == {"response_mime_type": "application/json"}
    assert "FACTS" in llm.calls[0]["contents"]


def test_rejected_reply_is_retried_with_the_violations(stale_facts):
    llm = FakeLLM(BAD_REPLY, GOOD_REPLY)
    exp = LLMExplainer(llm, model="m").explain(stale_facts)
    assert exp.generator == "llm" and exp.guardrail["attempts"] == 2
    assert any("number '30'" in v for v in exp.guardrail["violations"])  # the rejected attempt is kept
    assert "rejected by the checker" in llm.calls[1]["contents"] and "'30'" in llm.calls[1]["contents"]
    assert exp.token_usage["total_tokens"] == 240


def test_never_grounded_falls_back_to_the_template(stale_facts):
    llm = FakeLLM(BAD_REPLY)
    exp = LLMExplainer(llm, model="m", max_attempts=3).explain(stale_facts)
    assert len(llm.calls) == 3
    assert exp.generator == "template" and exp.model_used is None
    assert exp.guardrail["passed"] and exp.guardrail["attempts"] == 3
    assert "no LLM reply passed" in exp.guardrail["fallback_reason"]
    assert len(exp.guardrail["violations"]) >= 3
    assert exp.text == template_explanation(stale_facts).text
    assert exp.token_usage["total_tokens"] == 360


def test_fallback_false_raises(stale_facts):
    with pytest.raises(ExplanationError, match="no LLM reply passed"):
        LLMExplainer(FakeLLM(BAD_REPLY), model="m", fallback=False).explain(stale_facts)


def test_malformed_json_is_retried(stale_facts):
    exp = LLMExplainer(FakeLLM("not json at all", GOOD_REPLY), model="m").explain(stale_facts)
    assert exp.generator == "llm" and exp.guardrail["attempts"] == 2
    assert "not JSON" in exp.guardrail["violations"][0]


def test_rate_limits_wait_without_using_an_attempt(stale_facts):
    waits = []
    llm = FakeLLM(RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 7s."), GOOD_REPLY)
    exp = LLMExplainer(llm, model="m", max_attempts=1, sleep=waits.append).explain(stale_facts)
    assert exp.generator == "llm" and exp.guardrail["attempts"] == 1
    assert waits == [8.0]


def test_provider_errors_use_attempts_then_fall_back(stale_facts):
    exp = LLMExplainer(FakeLLM(RuntimeError("500 internal")), model="m", max_attempts=2).explain(stale_facts)
    assert exp.generator == "template"
    assert all("LLM call failed" in v for v in exp.guardrail["violations"])
    assert "LLM was unavailable" in exp.guardrail["fallback_reason"]  # not blamed on the guardrails


OVERLOADED = RuntimeError("503 UNAVAILABLE. {'error': {'code': 503, 'message': 'This model is currently "
                          "experiencing high demand.', 'status': 'UNAVAILABLE'}}")


def test_overload_backs_off_without_using_an_attempt(stale_facts):
    waits = []
    llm = FakeLLM(OVERLOADED, OVERLOADED, GOOD_REPLY)
    exp = LLMExplainer(llm, model="m", max_attempts=1, sleep=waits.append).explain(stale_facts)
    assert exp.generator == "llm" and exp.guardrail["attempts"] == 1
    assert waits == [6.0, 11.0]  # 5 s then 10 s backoff (+1 s margin)


def test_persistent_overload_falls_back_with_an_honest_reason(stale_facts):
    waits = []
    exp = LLMExplainer(FakeLLM(OVERLOADED), model="m", max_attempts=3, max_rate_limit_waits=2,
                       sleep=waits.append).explain(stale_facts)
    assert len(waits) == 2  # bounded
    assert exp.generator == "template"
    assert exp.guardrail["fallback_reason"].startswith("the LLM was unavailable")


def test_transient_delay_classification():
    from explain.generator import transient_delay

    assert transient_delay(RuntimeError("429 RESOURCE_EXHAUSTED retry in 3s"), 0) == 3.0
    assert transient_delay(OVERLOADED, 0) == 5.0 and transient_delay(OVERLOADED, 9) == 60.0
    assert transient_delay(RuntimeError("400 INVALID_ARGUMENT"), 0) is None


def test_needs_a_client_and_valid_attempts(stale_facts):
    with pytest.raises(ExplanationError):
        LLMExplainer(None).explain(stale_facts)
    with pytest.raises(ValueError):
        LLMExplainer(FakeLLM(GOOD_REPLY), max_attempts=0).explain(stale_facts)


def test_default_model_is_the_explanation_tier(stale_facts):
    llm = FakeLLM(GOOD_REPLY)
    LLMExplainer(llm).explain(stale_facts)
    assert llm.calls[0]["model"] == "gemini-3.6-flash"


def test_explain_report_dispatch():
    trace, _, _ = run_case(CASES_BY_NAME["injected-schema-mismatch-1"])
    report = score_trace(trace, ReferenceCorrector(), CASES_BY_NAME["injected-schema-mismatch-1"]).to_dict()
    assert explain_report(report, generator="template").generator == "template"
    with pytest.raises(ValueError):
        explain_report(report, generator="gpt")


# ---------------------------------------------------------------------
# template generator: always grounded
# ---------------------------------------------------------------------
@pytest.mark.parametrize("case", CASES + MULTI_FAULT_CASES, ids=[c["name"] for c in CASES + MULTI_FAULT_CASES])
def test_template_is_grounded_for_every_seed_case(case):
    facts = _facts(case)
    exp = template_explanation(facts)
    assert check_claims(exp.claims, facts).passed
    for root in facts.get("root_causes") or []:
        assert root.replace("_", " ") in exp.text


def test_template_for_unattributed_names_no_cause():
    facts = _facts(MULTI_FAULT_CASES[0], joint_fallback=False)
    exp = template_explanation(facts)
    assert facts["verdict"] == "unattributed" and "no root cause" in exp.text


def test_template_is_grounded_for_one_scenario_per_fault_mechanism():
    seen = {}  # (hook, label) -> first scenario whose fault makes the run fail
    for s in generate_scenarios():
        key = (s.hook, s.failure_type)
        if s.hook and key not in seen:
            _, _, ok = run_case(s.as_test_case())
            if not ok:
                seen[key] = s
    assert len(seen) == 8  # 7 hooks; force_amount yields two labels
    for hook, s in seen.items():
        facts = _facts(s.as_test_case())
        assert check_claims(template_explanation(facts).claims, facts).passed, hook


def _synthetic(verdict, roots=(), tie=False, failed=()):
    nodes = []
    for i, r in enumerate(("planner", "retriever", "tool_caller", "critic", "executor")):
        blame = (1.0 / len(roots)) if r in roots else 0.0
        nodes.append({"agent_role": r, "blame": blame, "rank": (list(roots).index(r) + 1) if r in roots else None,
                      "fixes": 1 if r in roots else 0, "valid_trials": 0 if r in failed else 1,
                      "outcome_after_intervention": r in roots, "correction_failed": r in failed,
                      "changed": r in roots})
    return {"original_correct": False, "verdict": verdict, "root_causes": list(roots),
            "primary_root_cause": roots[0] if roots else None, "contributors": list(roots), "tie": tie,
            "corrector": "llm", "trials_per_node": 1, "nodes": nodes}


@pytest.mark.parametrize("report", [
    _synthetic("root_cause", ("retriever", "critic"), tie=True),
    _synthetic("inconclusive", failed=("retriever", "critic", "tool_caller")),
    _synthetic("unattributed"),
], ids=["tie", "inconclusive", "unattributed-no-joint"])
def test_template_covers_the_other_verdict_shapes(report):
    facts = build_facts(report)
    exp = template_explanation(facts)
    assert check_claims(exp.claims, facts).passed
    if report["verdict"] == "root_cause":
        assert "root causes" in exp.text and "ranked first" in exp.text
    else:
        assert "no root cause" in exp.text


def test_template_never_exceeds_six_sentences(stale_facts):
    assert 1 <= len(template_claims(stale_facts)) <= 6


def test_format_shows_citations_and_values(stale_facts):
    text = format_explanation(template_explanation(stale_facts).to_dict())
    assert "Citations:" in text and "nodes.retriever.blame = 1" in text and "Guardrails: passed" in text


# ---------------------------------------------------------------------
# CT-3.2.4 eval kit
# ---------------------------------------------------------------------
def test_eval_set_covers_every_verdict_and_agent(tmp_path):
    from scripts.explanation_eval import CSV_COLUMNS, eval_cases, main, summarize

    cases = eval_cases()
    assert len(cases) == 15
    assert main(["--generator", "template", "--out-dir", str(tmp_path)]) == 0
    sheet = (tmp_path / "explanation_eval_v1_template.md").read_text(encoding="utf-8")
    for verdict in ("root_cause", "joint_cause", "unattributed", "not_failed"):
        assert f"verdict `{verdict}`" in sheet
    for role in ("planner", "retriever", "tool_caller", "critic", "executor"):
        assert f"@ {role}" in sheet

    csv_path = tmp_path / "explanation_eval_v1_template.csv"
    lines = csv_path.read_text(encoding="utf-8").splitlines()
    assert lines[0].split(",") == list(CSV_COLUMNS) and len(lines) == 16
    # simulate a reviewer
    import csv as _csv

    rows = list(_csv.DictReader(csv_path.open(encoding="utf-8")))
    for r in rows:
        r.update(supported="y", clarity="4", reviewer="tester")
    rows[2].update(supported="n", unsupported_claims="'retrieved the wrong file'")
    rows[-1]["supported"] = ""
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = _csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    out = summarize(csv_path)
    assert "reviewed: 14" in out and "unsupported claim: 1 (7% of reviewed)" in out
    assert "FLAGGED E03" in out and "NOT REVIEWED: E15" in out and "mean clarity: 4.0" in out
