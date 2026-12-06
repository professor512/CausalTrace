"""CT-3.1.4 / 3.1.5 / 3.1.6 — baseline classifier, evaluation protocol and
the SGC graph model. No database needed."""
import numpy as np
import pytest

from classifier.dataset import DEFAULT_DATASET_PATH, build_dataset, classification_rows, load_rows
from classifier.evaluate import (
    cross_validate,
    evaluate,
    gbm_predictor,
    grouped_folds,
    leave_one_fault_out,
    per_class_metrics,
    render_report,
    role_only_predictor,
    summary,
    weakest_class,
)
from classifier.features import FEATURE_NAMES
from classifier.gnn import (
    SGCClassifier,
    graph_rows,
    normalized_adjacency,
    propagate,
    sgc_feature_names,
    sgc_predictor,
    with_graph_features,
)
from classifier.model import (
    FailureClassifier,
    default_training_rows,
    lightgbm_available,
    load_default_classifier,
)
from classifier.scenarios import generate_scenarios
from classifier.taxonomy import FAILURE_TYPES


@pytest.fixture(scope="module")
def rows():
    return classification_rows(load_rows(DEFAULT_DATASET_PATH))


@pytest.fixture(scope="module")
def cv_rows(rows):
    return [r for r in rows if not r["seed_group"]]


@pytest.fixture(scope="module")
def default_clf():
    return load_default_classifier(refresh=True)


# ---------------------------------------------------------------------
# CT-3.1.4 model
# ---------------------------------------------------------------------
def test_default_model_holds_out_the_seed_groups(rows, default_clf):
    train = default_training_rows(rows)
    assert not any(r["seed_group"] for r in train)
    assert default_clf.metadata["n_rows"] == len(train) < len(rows)
    assert set(default_clf.trained_classes) == set(FAILURE_TYPES)


def test_seed_cases_are_classified_out_of_sample(rows, default_clf):
    seeds = [r for r in rows if r["seed_case"]]
    preds = default_clf.predict([r["features"] for r in seeds])
    assert [p.failure_type for p in preds] == [r["label"] for r in seeds]


def test_probabilities_cover_the_taxonomy_and_sum_to_one(rows, default_clf):
    proba = default_clf.predict_proba([r["features"] for r in rows[:20]])
    assert proba.shape == (20, len(FAILURE_TYPES))
    assert np.allclose(proba.sum(axis=1), 1.0)
    p = default_clf.predict([rows[0]["features"]])[0]
    assert set(p.probabilities) == set(FAILURE_TYPES) and p.confidence == max(p.probabilities.values())


def test_training_is_deterministic(cv_rows):
    a = FailureClassifier().fit(cv_rows[::2]).predict_proba([r["features"] for r in cv_rows[1::2]])
    b = FailureClassifier().fit(cv_rows[::2]).predict_proba([r["features"] for r in cv_rows[1::2]])
    assert np.array_equal(a, b)


def test_class_missing_from_training_gets_zero_probability(cv_rows):
    no_stale = [r for r in cv_rows if r["label"] != "stale_retrieval"]
    clf = FailureClassifier().fit(no_stale)
    proba = clf.predict_proba([r["features"] for r in cv_rows[:5]])
    assert np.all(proba[:, FAILURE_TYPES.index("stale_retrieval")] == 0)


def test_missing_features_are_nan_not_errors(default_clf):
    p = default_clf.predict([{"role_is_tool_caller": 1.0}])[0]  # everything else unknown
    assert p.failure_type in FAILURE_TYPES


def test_rejects_labels_outside_the_taxonomy(cv_rows):
    bad = [{**r, "label": "timeout"} for r in cv_rows[:3]] + cv_rows[3:10]
    with pytest.raises(ValueError):
        FailureClassifier().fit(bad)


def test_save_and_load_round_trip(tmp_path, cv_rows):
    clf = FailureClassifier().fit(cv_rows)
    path = clf.save(tmp_path / "m.joblib")
    assert path.with_suffix(".json").exists()
    back = FailureClassifier.load(path)
    X = [r["features"] for r in cv_rows[:30]]
    assert np.array_equal(clf.predict_proba(X), back.predict_proba(X))
    assert back.feature_names == FEATURE_NAMES and back.version == clf.version


def test_load_refuses_another_sklearn_version(tmp_path, cv_rows, monkeypatch):
    import sklearn

    path = FailureClassifier().fit(cv_rows).save(tmp_path / "m.joblib")
    monkeypatch.setattr(sklearn, "__version__", "0.0.1")
    with pytest.raises(ValueError, match="retrain"):
        FailureClassifier.load(path)


def test_unknown_backend_and_optional_lightgbm(cv_rows):
    with pytest.raises(ValueError):
        FailureClassifier("xgboost").fit(cv_rows)
    if not lightgbm_available():
        with pytest.raises(RuntimeError, match="lightgbm"):
            FailureClassifier("lightgbm").fit(cv_rows)
    else:  # pragma: no cover - only where lightgbm is installed
        clf = FailureClassifier("lightgbm").fit(cv_rows)
        assert clf.feature_importance() is not None


# ---------------------------------------------------------------------
# CT-3.1.5 evaluation
# ---------------------------------------------------------------------
def test_metric_helpers():
    pc = per_class_metrics(["other", "other", "schema_mismatch"], ["other", "schema_mismatch", "schema_mismatch"])
    assert pc["other"] == {"precision": 1.0, "recall": 0.5, "f1": pytest.approx(2 / 3), "support": 2}
    assert pc["schema_mismatch"]["precision"] == 0.5
    assert summary(["other"], ["other"])["macro_f1"] == 1.0  # absent classes not averaged in
    assert weakest_class(pc) == "schema_mismatch"
    tied = {c: {"f1": 1.0, "support": 5} for c in FAILURE_TYPES}
    assert weakest_class(tied, {c: 0.99 if c == "other" else 1.0 for c in FAILURE_TYPES}) == "other"


def test_folds_never_split_a_base_query(cv_rows):
    folds = grouped_folds(cv_rows)
    assert len(folds) == 5
    seen = set()
    for tr, te in folds:
        train_groups = {cv_rows[i]["group"] for i in tr}
        test_groups = {cv_rows[i]["group"] for i in te}
        assert not train_groups & test_groups
        seen |= set(te)
    assert seen == set(range(len(cv_rows)))


def test_gbm_beats_both_baselines_in_grouped_cv(cv_rows):
    folds = grouped_folds(cv_rows)
    gbm = cross_validate(cv_rows, gbm_predictor(), folds)
    role = cross_validate(cv_rows, role_only_predictor, folds)
    assert gbm["macro_f1"] >= 0.95
    assert gbm["macro_f1"] > role["macro_f1"] + 0.2
    for c in FAILURE_TYPES:
        assert gbm["per_class"][c]["support"] > 0


def test_leave_one_fault_out_holds_out_whole_mechanisms(cv_rows):
    lofo = leave_one_fault_out(cv_rows, role_only_predictor)
    assert {v["label"] for v in lofo.values()} == {"hallucinated_tool_arg", "context_truncation", "other"}
    assert "critic.truncate_fields->context_truncation" in lofo
    assert all(0.0 <= v["recall"] <= 1.0 and v["n"] > 0 for v in lofo.values())


@pytest.fixture(scope="module")
def full_eval():
    return evaluate(load_rows(DEFAULT_DATASET_PATH), with_importance=False)


def test_full_evaluation_names_a_weakest_class(full_eval):
    assert full_eval["headline_weakest"] in FAILURE_TYPES
    assert full_eval["gbm"]["weakest_class"] in FAILURE_TYPES
    assert full_eval["seed_holdout"]["accuracy"] == 1.0
    assert set(full_eval["seed_holdout"]["seed_cases"]) == {
        "injected-hallucinated-tool-arg-1", "injected-schema-mismatch-1",
        "injected-stale-retrieval-1", "injected-context-truncation-1"}
    assert set(full_eval["leave_one_intent_out"]) == {
        "order_status", "return_eligibility", "policy_question", "refund"}


def test_report_renders_every_section(full_eval):
    text = render_report(full_eval)
    for heading in ("## Headline", "## Per class", "## Ablations", "leave one fault mechanism out",
                    "leave one intent out", "## Weakest class", "## Seed holdout"):
        assert heading in text


# ---------------------------------------------------------------------
# CT-3.1.6 GNN (SGC)
# ---------------------------------------------------------------------
def test_normalized_adjacency_of_a_chain():
    A = normalized_adjacency(3, [(0, 1), (1, 2)])
    assert np.allclose(A, A.T)
    # degrees with self loops: 2, 3, 2
    assert A[0, 0] == pytest.approx(1 / 2) and A[1, 1] == pytest.approx(1 / 3)
    assert A[0, 1] == pytest.approx(1 / np.sqrt(6)) and A[0, 2] == 0


def test_propagate_mixes_in_neighbours_and_reads_nan_as_zero():
    X = np.array([[1.0, np.nan], [0.0, 0.0], [0.0, 0.0]])
    H = propagate(X, normalized_adjacency(3, [(0, 1), (1, 2)]), k=2)
    assert H.shape == (3, 6)
    assert not np.isnan(H).any()
    assert H[1, 2] > 0 and H[2, 2] == 0 and H[2, 4] > 0  # 1 hop reaches node 1, 2 hops node 2


@pytest.fixture(scope="module")
def small_graph():
    groups = {"order_status:1042:t0", "order_status:1055:t1", "refund:1042:t0", "refund:1061:t1",
              "return_eligibility:1042:t0", "return_eligibility:1061:t2", "policy_question:standard:t0",
              "policy_question:gift_card:t0", "return_eligibility:1055:t0", "refund:1073:t2"}
    ds = build_dataset([s for s in generate_scenarios() if s.group in groups])
    rows = classification_rows(ds.rows())
    return rows, graph_rows(ds)


def test_graph_rows_cover_every_labelled_run(small_graph):
    rows, graph = small_graph
    assert set(graph) == {r["scenario"] for r in rows}
    assert set(next(iter(graph.values()))) == set(sgc_feature_names())


def test_sgc_learns_the_classes(small_graph):
    rows, graph = small_graph
    g_rows = with_graph_features(rows, graph)
    clf = SGCClassifier().fit(g_rows)
    proba = clf.predict_proba(g_rows)
    assert np.allclose(proba.sum(axis=1), 1.0)
    acc = np.mean([FAILURE_TYPES[int(np.argmax(p))] == r["label"] for p, r in zip(proba, g_rows)])
    assert acc > 0.9
    labels, true_p = sgc_predictor()(g_rows[::2], g_rows[1::2])
    assert len(labels) == len(true_p) == len(g_rows[1::2])
