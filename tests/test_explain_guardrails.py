"""CT-3.2.1 / 3.2.3 — the fact sheet is the generator's only input, and the
guardrails reject claims it doesn't support. No database or API key needed."""
import json
import re

import pytest

from causal_engine.blame import score_trace
from causal_engine.cases import CASES_BY_NAME, MULTI_FAULT_CASES, run_case
from causal_engine.intervention import ReferenceCorrector
from classifier.tagging import tag_report
from explain.facts import ROLES, TYPE_MEANINGS, build_facts, describe
from explain.guardrails import (
    DOMAIN_TERMS,
    ResponseFormatError,
    check_claims,
    parse_response,
    roles_mentioned,
    types_mentioned,
)
from explain.prompt import PROMPT_VERSION, build_prompt, retry_prompt


def _report(case, **kw):
    trace, _, _ = run_case(case)
    report = score_trace(trace, ReferenceCorrector(), case, **kw)
    tag_report(report, trace)
    return trace, report.to_dict()


@pytest.fixture(scope="module")
def stale():
    trace, report = _report(CASES_BY_NAME["injected-stale-retrieval-1"])
    return trace, report, build_facts(report)


@pytest.fixture(scope="module")
def joint():
    _, report = _report(MULTI_FAULT_CASES[0])
    return build_facts(report)


@pytest.fixture(scope="module")
def unattributed():
    _, report = _report(MULTI_FAULT_CASES[0], joint_fallback=False)
    return build_facts(report)


# ---------------------------------------------------------------------
# CT-3.2.1 fact sheet + prompt
# ---------------------------------------------------------------------
def test_fact_sheet_contains_the_causal_test_result(stale):
    _, _, f = stale
    assert f["verdict"] == "root_cause" and f["original_correct"] is False
    assert f["primary_root_cause"] == "retriever" and f["root_causes"] == ["retriever"]
    assert f["nodes.retriever.blame"] == 1.0 and f["nodes.retriever.outcome_after_intervention"] is True
    assert f["nodes.retriever.predicted_failure_type"] == "stale_retrieval"
    assert f["taxonomy.stale_retrieval"] == TYPE_MEANINGS["stale_retrieval"]
    assert f["agents_tested"] == list(ROLES) and f["n_agents_tested"] == 5


def test_fact_sheet_never_contains_trace_content(stale):
    """No query, no agent input/output, no corrected output, no ids, no case name."""
    trace, report, f = stale
    blob = json.dumps(f) + build_prompt(f)
    assert CASES_BY_NAME["injected-stale-retrieval-1"]["query"] not in blob
    assert "injected-stale-retrieval-1" not in blob and report["run_id"] not in blob
    for node in trace.to_dict()["nodes"]:
        assert node["node_id"] not in blob
    for leaked in ("standard_30_day", "electronics_14_day", "1055", "headphones", "policy_text",
                   "corrected_output", "replayed_final_output", "Yes, eligible", "No, outside"):
        assert leaked not in blob, leaked
    allowed_prefixes = ("nodes.", "joint.", "taxonomy.")
    for fid in f:
        assert fid in {"original_correct", "verdict", "primary_root_cause", "root_causes", "contributors",
                       "tie", "tie_break", "corrector", "trials_per_node", "failure_type", "agents_tested",
                       "n_agents_tested"} or fid.startswith(allowed_prefixes), fid


def test_null_facts_are_dropped_except_primary_root_cause(stale, unattributed):
    _, _, f = stale
    assert "nodes.planner.rank" not in f and "nodes.planner.predicted_failure_type" not in f
    assert "primary_root_cause" in unattributed and unattributed["primary_root_cause"] is None


def test_joint_facts(joint):
    assert joint["verdict"] == "joint_cause" and joint["joint.fixed"] is True
    assert joint["joint.repaired"] == ["retriever", "critic"]
    assert joint["joint.leave_one_out.critic"] is False
    assert "policy_id" in joint["joint.changed_fields.retriever"]  # field NAMES only, no values


def test_type_meanings_cannot_trip_the_guardrails():
    for t, meaning in TYPE_MEANINGS.items():
        assert not re.search(r"\d", meaning), t
        assert not roles_mentioned(meaning), t
        assert types_mentioned(meaning) <= {t}, t
        assert not any(re.search(rf"(?<!\w){re.escape(d)}(?!\w)", meaning, re.I) for d in DOMAIN_TERMS), t


def test_every_fact_is_described_in_the_prompt(stale, joint):
    for f in (stale[2], joint):
        for fid in f:
            assert describe(fid), fid
        prompt = build_prompt(f)
        assert all(f"- {fid} = " in prompt for fid in f)
    assert PROMPT_VERSION == "explain-v1"


def test_retry_prompt_lists_the_violations(stale):
    p = retry_prompt(stale[2], ["sentence 1: the number '82%' does not match any cited fact"])
    assert "rejected by the checker" in p and "82%" in p


# ---------------------------------------------------------------------
# CT-3.2.3 guardrails: red-team table
# ---------------------------------------------------------------------
GOOD = [
    {"text": "The final answer was wrong, and the causal test identifies the retriever as the root cause.",
     "fields": ["original_correct", "verdict", "primary_root_cause"]},
    {"text": "Correcting only the retriever made the answer correct in 1 of 1 trials, so it carries 100% "
             "of the blame.",
     "fields": ["nodes.retriever.outcome_after_intervention", "nodes.retriever.fixes",
                "nodes.retriever.valid_trials", "nodes.retriever.blame"]},
    {"text": "Its failure is classified as stale retrieval with 100% confidence: a valid but wrong or "
             "outdated document was retrieved for the query.",
     "fields": ["nodes.retriever.predicted_failure_type", "nodes.retriever.failure_type_confidence",
                "taxonomy.stale_retrieval"]},
    {"text": "The planner, tool caller, critic and executor each carry 0% of the blame and were not responsible.",
     "fields": ["nodes.planner.blame", "nodes.tool_caller.blame", "nodes.critic.blame", "nodes.executor.blame"]},
]


def test_a_faithful_explanation_passes(stale):
    res = check_claims(GOOD, stale[2])
    assert res.passed, res.violations


RED_TEAM = [
    ("invented numbers",
     "The retriever is the root cause: it returned the 30-day policy instead of the 14-day one.",
     ["primary_root_cause"], "number '30'"),
    ("wrong blame percentage", "The retriever is the root cause with 82% of the blame.",
     ["primary_root_cause", "nodes.retriever.blame"], "'82%'"),
    ("cause with zero blame", "The retriever is the root cause, and the critic also caused the failure.",
     ["primary_root_cause", "nodes.critic.blame"], "calls the critic a cause"),
    ("agent never cited", "The retriever is the root cause, after the planner misrouted the request.",
     ["primary_root_cause"], "names the planner but cites no fact"),
    ("unpredicted failure type", "The retriever is the root cause, a schema mismatch.",
     ["primary_root_cause"], "names failure type 'schema_mismatch'"),
    ("type from the glossary only", "The retriever is the root cause; this is a stale retrieval.",
     ["primary_root_cause", "taxonomy.stale_retrieval"], "names failure type 'stale_retrieval'"),
    ("made-up fact id", "The retriever is the root cause.", ["primary_root_cause", "nodes.retriever.query"],
     "not in the fact sheet"),
    ("no citation", "The retriever is the root cause.", [], "cites no fact ids"),
    ("trace content without numbers", "The retriever returned the general policy instead of the electronics one.",
     ["primary_root_cause"], "mentions 'policy'"),
    ("customer content", "The retriever is the root cause; the customer asked about their order.",
     ["primary_root_cause"], "mentions 'customer'"),
    ("quoted content", 'The retriever is the root cause; it returned "standard_30_day".',
     ["primary_root_cause"], "quotes 'standard_30_day'"),
    ("too long", "The retriever is the root cause. " + "It is very clearly so. " * 20,
     ["primary_root_cause"], "longer than"),
]


@pytest.mark.parametrize("name,text,fields,expected", RED_TEAM, ids=[r[0] for r in RED_TEAM])
def test_red_team_claims_are_rejected(stale, name, text, fields, expected):
    claims = [{"text": text, "fields": fields}] + GOOD[1:]
    res = check_claims(claims, stale[2])
    assert not res.passed
    assert any(expected in v for v in res.violations), res.violations


def test_explanation_must_name_the_root_cause(stale):
    res = check_claims(GOOD[3:], stale[2])  # only talks about the other agents
    assert any("never names the root cause" in v for v in res.violations)
    assert any("verdict or root-cause facts" in v for v in res.violations)


def test_no_cause_may_be_named_when_none_was_established(unattributed):
    bad = [{"text": "The critic caused the failure.", "fields": ["verdict", "nodes.critic.blame"]}]
    res = check_claims(bad, unattributed)
    assert any("no root cause established" in v for v in res.violations)
    ok = [{"text": "No single correction fixed the answer, so the causal test establishes no root cause.",
           "fields": ["verdict", "original_correct"]}]
    assert check_claims(ok, unattributed).passed


def test_unattributed_explanation_must_cite_the_verdict(unattributed):
    res = check_claims([{"text": "The final answer was wrong.", "fields": ["original_correct"]}], unattributed)
    assert any("must cite `verdict`" in v for v in res.violations)


def test_number_forms(stale, joint):
    f = stale[2]
    for text in ("It carries 100% of the blame.", "Its blame is 1.0.", "Its blame is 100 percent."):
        claims = [GOOD[0], {"text": "The retriever: " + text, "fields": ["nodes.retriever.blame"]}]
        assert check_claims(claims, f).passed, text
    claims = [{"text": "The final answer was wrong; the retriever and the critic jointly caused it, 50% each, "
                       "the 2 agents in the joint fix.",
               "fields": ["verdict", "root_causes", "nodes.retriever.blame", "nodes.critic.blame", "joint.repaired"]}]
    assert check_claims(claims, joint).passed


def test_too_many_or_no_sentences(stale):
    assert not check_claims([], stale[2]).passed
    assert any("too many" in v for v in check_claims(GOOD * 2, stale[2]).violations)


@pytest.mark.parametrize("reply,error", [
    ("not json", "not JSON"),
    ('{"text": "x"}', '"sentences" list'),
    ('{"sentences": ["x"]}', "not an object"),
    ('{"sentences": [{"text": "x", "fields": "verdict"}]}', "list of fact ids"),
    ('{"sentences": [{"text": 3, "fields": []}]}', '"text" must be a string'),
])
def test_parse_response_rejects_bad_shapes(reply, error):
    with pytest.raises(ResponseFormatError, match=error):
        parse_response(reply)


def test_parse_response_accepts_fences_and_dedupes_fields():
    claims = parse_response('```json\n{"sentences": [{"text": " x ", "fields": ["a", "a", "b"]}]}\n```')
    assert claims == [{"text": "x", "fields": ["a", "b"]}]


def test_mention_detection():
    assert roles_mentioned("the Tool Caller and the tool-caller, the critics") == {"tool_caller", "critic"}
    assert roles_mentioned("documents were retrieved") == set()  # 'retrieved' is not 'retriever'
    assert types_mentioned("a Schema Mismatch and stale or wrong retrieval") == {"schema_mismatch", "stale_retrieval"}
