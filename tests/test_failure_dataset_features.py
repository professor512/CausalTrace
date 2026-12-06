"""CT-3.1.2 / 3.1.3 — the labelled dataset and the per-node features.
No database needed."""
import copy
import math

import pytest

from causal_engine.blame import score_trace
from causal_engine.cases import CASES_BY_NAME, run_case
from causal_engine.intervention import ReferenceCorrector
from causal_engine.replay import role_schemas
from classifier.dataset import (
    DEFAULT_DATASET_PATH,
    INVALID_GROUP,
    MASKED,
    build_dataset,
    classification_rows,
    load_rows,
    rows_from_csv,
    rows_to_csv,
)
from classifier.features import (
    FEATURE_NAMES,
    OUTPUT_FIELDS,
    clean_input,
    from_snapshot,
    node_features,
    snapshot,
)
from classifier.scenarios import generate_scenarios
from classifier.taxonomy import FAILURE_TYPES
from stage_inputs import ALL_INJECTION_KEYS

# a few base queries covering every intent, the four seed groups, and one
# group the oracle rejects (gift-card return: retriever tie -> 30-day policy)
SAMPLE_GROUPS = {
    "order_status:1042:t0", "refund:1042:t0", "return_eligibility:1042:t0",
    "return_eligibility:1055:t0", "policy_question:gift_card:t0", "return_eligibility:1088:t0",
}


@pytest.fixture(scope="module")
def sample():
    return build_dataset([s for s in generate_scenarios() if s.group in SAMPLE_GROUPS])


@pytest.fixture(scope="module")
def committed():
    return load_rows(DEFAULT_DATASET_PATH)


def _features_for(case_name):
    case = CASES_BY_NAME[case_name]
    trace, _, _ = run_case(case)
    report = score_trace(trace, ReferenceCorrector(), case)
    return trace.to_dict(), report.to_dict(), {r["agent_role"]: r["features"] for r in
                                               node_features(trace.to_dict(), report.to_dict())}


# ---------------------------------------------------------------------
# dataset
# ---------------------------------------------------------------------
def test_sample_keeps_only_failed_correctly_attributed_runs(sample):
    assert sample.runs
    assert "return_eligibility:1088:t0" in sample.invalid_groups   # pipeline limitation, not trained on
    counts = sample.drop_counts()
    assert counts[INVALID_GROUP] > 0 and counts[MASKED] > 0 and counts.get("misattributed", 0) == 0
    for run in sample.runs:
        blamed = [n["agent_role"] for n in run.nodes if n["blame"] > 0]
        assert blamed == [run.scenario.ground_truth_role]


def test_every_kept_run_yields_one_labelled_row(sample):
    rows = sample.rows()
    labelled = classification_rows(rows)
    assert len(labelled) == len(sample.runs)
    assert {r["label"] for r in labelled} <= set(FAILURE_TYPES)
    assert all(not r["label"] for r in rows if not r["blamed"])


def test_committed_dataset_matches_a_fresh_generation(sample, committed):
    """Freshness on a sample (the full check: generate_failure_dataset.py --check)."""
    fresh = {r["scenario"]: r for r in classification_rows(sample.rows())}
    stored = {r["scenario"]: r for r in committed if r["group"] in SAMPLE_GROUPS}
    assert set(fresh) == set(stored)
    round_trip = {r["scenario"]: r for r in rows_from_csv(rows_to_csv(fresh.values()))}
    for name, row in stored.items():
        a, b = round_trip[name]["features"], row["features"]
        assert a.keys() == b.keys()
        assert all((math.isnan(a[k]) and math.isnan(b[k])) or a[k] == b[k] for k in a), name
        assert (row["label"], row["agent_role"], row["seed_group"]) == (
            round_trip[name]["label"], round_trip[name]["agent_role"], round_trip[name]["seed_group"])


def test_committed_dataset_shape(committed):
    assert len(committed) > 900
    assert {r["label"] for r in committed} == set(FAILURE_TYPES)
    assert sum(bool(r["seed_case"]) for r in committed) == 4
    assert all(r["blamed"] for r in committed)
    assert set(committed[0]["features"]) == set(FEATURE_NAMES)


def test_csv_round_trip_keeps_nan_and_bools(sample):
    rows = sample.rows()
    back = rows_from_csv(rows_to_csv(rows))
    assert [r["blamed"] for r in back] == [r["blamed"] for r in rows]
    f0, b0 = rows[0]["features"], back[0]["features"]
    assert all((math.isnan(f0[k]) and math.isnan(b0[k])) or abs(f0[k] - b0[k]) < 1e-6 for k in f0)


# ---------------------------------------------------------------------
# features
# ---------------------------------------------------------------------
def test_feature_names_are_stable_and_unique():
    assert len(FEATURE_NAMES) == len(set(FEATURE_NAMES))
    schema_fields = {k for s in role_schemas().values() for k in s["properties"]}
    assert schema_fields <= set(OUTPUT_FIELDS), schema_fields - set(OUTPUT_FIELDS)


@pytest.mark.parametrize("case_name", [
    "injected-hallucinated-tool-arg-1", "injected-schema-mismatch-1",
    "injected-stale-retrieval-1", "injected-context-truncation-1",
])
def test_features_never_read_injection_hooks(case_name):
    trace, report, feats = _features_for(case_name)
    stripped = copy.deepcopy(trace)
    for n in stripped["nodes"]:
        n["input"] = {k: v for k, v in n["input"].items() if k not in ALL_INJECTION_KEYS}
    again = {r["agent_role"]: r["features"] for r in node_features(stripped, report)}
    for role in feats:
        a, b = feats[role], again[role]
        assert all((math.isnan(a[k]) and math.isnan(b[k])) or a[k] == b[k] for k in a), role


def test_clean_input_removes_every_hook():
    assert clean_input({"query": "q", "force_query_type": "x", "truncate_fields": ["a"]}) == {"query": "q"}


def test_signatures_of_the_four_seed_failures():
    _, _, f = _features_for("injected-schema-mismatch-1")
    t = f["tool_caller"]
    assert t["out_error_type"] == 1 and t["diff_n_str_to_number"] >= 1 and t["out_n_numeric_strings"] == 1

    _, _, f = _features_for("injected-hallucinated-tool-arg-1")
    t = f["tool_caller"]
    assert t["io_n_ungrounded_ids"] >= 1 and t["diff_field_args.order_id"] == 1
    assert t["diff_n_type_changes"] == 0

    _, _, f = _features_for("injected-stale-retrieval-1")
    r = f["retriever"]
    assert r["diff_field_policy_id"] == 1 and r["out_match_score_delta"] > 0

    _, _, f = _features_for("injected-context-truncation-1")
    c = f["critic"]
    assert c["out_used_fallback"] == 1 and c["diff_n_null_to_value"] >= 1


def test_blame_features_follow_the_report():
    _, report, f = _features_for("injected-stale-retrieval-1")
    assert f["retriever"]["causal_blame"] == 1.0 and f["retriever"]["causal_is_primary"] == 1
    assert f["planner"]["causal_blame"] == 0.0 and f["planner"]["causal_is_rank1"] == 0
    assert f["retriever"]["causal_verdict_root_cause"] == 1


def test_snapshot_is_json_safe_and_reversible():
    import json

    _, _, f = _features_for("injected-context-truncation-1")
    snap = snapshot(f["critic"])
    assert json.loads(json.dumps(snap)) == snap
    back = from_snapshot(snap)
    assert all((math.isnan(back[k]) and math.isnan(v)) or back[k] == v for k, v in f["critic"].items())
