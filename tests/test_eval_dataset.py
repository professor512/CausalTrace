"""CT-4.2 — the held-out evaluation dataset: held out from the classifier's
training grid, reproducible, and labelled correctly (labels re-checked here
by re-running the pipeline, never by asking CausalTrace)."""
import json
import random
import warnings
from types import SimpleNamespace

import pytest

from causal_engine.blame import score_trace
from causal_engine.cases import run_case
from causal_engine.intervention import ReferenceCorrector
from classifier.scenarios import generate_scenarios
from evaluation import llm_subset
from evaluation.dataset import (
    DEFAULT_EVAL_PATH,
    build_eval_dataset,
    load_eval_items,
    single_faults,
    split_of,
)


@pytest.fixture(scope="module")
def ds():
    return build_eval_dataset()


@pytest.fixture(scope="module")
def items(ds):
    return ds.items


def _run(item, kwargs):
    case = {"query": item.query, "pipeline_kwargs": kwargs, "correctness_check_type": item.correctness_check_type,
            "correctness_check_spec": item.correctness_check_spec}
    return run_case(case)[2]


# ---------------------------------------------------------------- held out (4.2.5)
def test_no_eval_query_is_in_the_training_grid(items):
    train_queries = {s.query for s in generate_scenarios()}
    assert not {i.query for i in items} & train_queries
    assert all(i.group.startswith("eval:") for i in items)


def test_fault_values_are_new_where_the_hook_allows(items):
    singles = [i for i in items if i.kind == "single"]
    seen = {}
    for i in singles:
        f = i.faults[0]
        seen.setdefault(f["hook"], set()).add(f["seen_value"])
    # only 3 policies and 5 query types exist: those values are necessarily reused
    assert seen["planner.force_query_type"] == {True} and seen["retriever.force_policy_id"] == {True}
    for hook in ("tool_caller.force_amount", "tool_caller.force_order_id", "critic.truncate_fields",
                 "executor.drop_context_fields"):
        assert seen[hook] == {False}, hook
    train = {json.dumps(s.pipeline_kwargs, sort_keys=True) for s in generate_scenarios()}
    for i in singles:
        if not i.faults[0]["seen_value"]:
            assert json.dumps(i.pipeline_kwargs, sort_keys=True) not in train


# ---------------------------------------------------------------- reproducible
def test_committed_dataset_matches_a_fresh_build(items):
    committed = [i.to_dict() for i in load_eval_items(DEFAULT_EVAL_PATH)]
    assert committed == [i.to_dict() for i in items], "rerun: python scripts/build_eval_dataset.py"


def test_splits_are_by_base_query(items):
    by_group = {}
    for i in items:
        by_group.setdefault(i.group, set()).add(i.split)
    assert all(len(s) == 1 for s in by_group.values())
    dev = sum(1 for s in by_group.values() if s == {"dev"}) / len(by_group)
    assert 0.15 <= dev <= 0.45
    assert split_of("eval:x") == split_of("eval:x")


def test_size_and_coverage(ds):
    s = ds.summary()
    assert s["items"] >= 100 and s["single_labelled"] >= 100
    assert set(s["single_by_failure_type"]) == {"hallucinated_tool_arg", "schema_mismatch", "stale_retrieval",
                                                "context_truncation", "other"}
    assert s["multi_joint"] > 0 and s["organic"] > 0 and s["golden"] == s["base_queries"]


# ---------------------------------------------------------------- labels (4.2.4), re-checked
def test_golden_items_are_right_and_singles_match_their_hook(items):
    rng = random.Random(4)
    golden = [i for i in items if i.kind == "golden"]
    assert all(_run(i, {}) for i in golden)
    labelled = [i for i in items if i.kind == "single" and i.status == "labelled"]
    for i in rng.sample(labelled, 40):
        f = i.faults[0]
        assert not _run(i, i.pipeline_kwargs), i.name
        assert i.expected_verdict == "root_cause" and i.expected_roots == [f["role"]]
        assert i.expected_failure_types == {f["role"]: f["failure_type"]}
    masked = [i for i in items if i.kind == "single" and i.status == "masked"]
    for i in rng.sample(masked, 20):
        assert _run(i, i.pipeline_kwargs) and i.expected_verdict == "not_failed"


def test_multi_fault_labels_follow_fault_removal(items):
    multi = [i for i in items if i.kind == "multi" and i.status == "labelled"]
    for i in multi:
        a, b = i.faults
        only_a, only_b = _run(i, {b["key"]: b["value"]}), _run(i, {a["key"]: a["value"]})  # one fault removed
        assert not _run(i, i.pipeline_kwargs)
        if i.expected_verdict == "joint_cause":
            assert not only_a and not only_b and i.expected_roots == [a["role"], b["role"]], i.name
        else:
            fixes = [r for r, ok in ((a["role"], only_a), (b["role"], only_b)) if ok]
            assert sorted(i.expected_roots) == sorted(fixes), i.name


def test_organic_items_are_real_pipeline_failures(items):
    organic = [i for i in items if i.kind == "organic"]
    assert organic and all(not i.faults for i in organic)
    for i in organic:
        assert not _run(i, {})  # clean pipeline wrong, no fault injected
        assert i.expected_roots == ["retriever"] and i.expected_failure_types == {"retriever": "stale_retrieval"}
        policy = i.label_method.split("(")[1].split(")")[0]
        assert _run(i, {"force_policy_id": policy})  # the oracle's document fixes it


def test_items_feed_the_causal_engine(items):
    """Smoke test for CT-4.3: an item is a valid test case for score_trace."""
    item = next(i for i in items if i.kind == "single" and i.status == "labelled"
                and i.faults[0]["hook"] == "retriever.force_policy_id")
    case = item.as_test_case()
    trace = run_case(case)[0].to_dict()
    report = score_trace(trace, ReferenceCorrector(), case)
    assert report.verdict == "root_cause" and report.root_causes == ["retriever"]


def test_novel_order_ids_never_collide():
    from classifier.scenarios import BaseQuery

    for oid in ("1042", "1055", "1061", "1073", "1088", "1099"):
        ids = [f.value for f in single_faults(BaseQuery("g", "order_status", "q", oid)) if f.key == "force_order_id"]
        assert ids and oid not in ids and len(set(ids)) == len(ids)


# ---------------------------------------------------------------- LLM subset (mechanics, no LLM)
class FakeRun:
    """Stands in for run_case(llm_client=...): scripted correctness, optional
    agent fallback warnings, a trace with to_dict()."""

    def __init__(self, correct=lambda case: True, fallback=lambda case: False, fail=lambda case: False):
        self.correct, self.fallback, self.fail, self.calls = correct, fallback, fail, []

    def __call__(self, case, llm_client=None):
        self.calls.append(case)
        if self.fail(case):
            raise TimeoutError("read timed out")
        if self.fallback(case):
            warnings.warn("llm_based_plan failed (TimeoutError()); falling back to rule_based_plan.")
        trace = SimpleNamespace(to_dict=lambda: {"run_id": "r", "nodes": [], "edges": []})
        return trace, SimpleNamespace(final_output={"response_text": "x"}), self.correct(case)


def test_llm_selection_is_deterministic_and_stratified(items):
    sel = llm_subset.select_llm_items(items)
    assert [i.name for i in sel] == [i.name for i in llm_subset.select_llm_items(items)]
    assert all(i.split == "test" for i in sel)
    kinds = {i.kind for i in sel}
    assert kinds == {"organic", "golden", "single"}
    per_type = {}
    for i in sel:
        if i.kind == "single":
            per_type[i.faults[0]["failure_type"]] = per_type.get(i.faults[0]["failure_type"], 0) + 1
    assert len(per_type) == 5 and max(per_type.values()) <= llm_subset.PER_TYPE


def test_llm_labels(items):
    single = next(i for i in items if i.kind == "single" and i.status == "labelled" and i.split == "test")
    golden = next(i for i in items if i.kind == "golden" and i.group == single.group)
    clean_ok = lambda case: not case["pipeline_kwargs"]  # noqa: E731

    rec = llm_subset.label_llm_item(single, None, {}, FakeRun(correct=clean_ok))
    assert rec["status"] == "labelled" and rec["expected_roots"] == [single.faults[0]["role"]] and rec["trace"]
    assert llm_subset.label_llm_item(single, None, {}, FakeRun())["status"] == "masked"
    assert llm_subset.label_llm_item(single, None, {}, FakeRun(correct=lambda c: False))["status"] == "invalid_clean"
    fb = FakeRun(correct=clean_ok, fallback=lambda c: bool(c["pipeline_kwargs"]))
    assert llm_subset.label_llm_item(single, None, {}, fb)["status"] == "llm_fallback"
    assert llm_subset.label_llm_item(golden, None, {}, FakeRun())["status"] == "labelled"

    organic = next(i for i in items if i.kind == "organic")
    fixed_by_oracle = FakeRun(correct=lambda c: "force_policy_id" in c["pipeline_kwargs"])
    rec = llm_subset.label_llm_item(organic, None, {}, fixed_by_oracle)
    assert rec["status"] == "labelled" and rec["expected_roots"] == ["retriever"]
    assert fixed_by_oracle.calls[1]["pipeline_kwargs"] == {"force_policy_id": organic.label_method.split("(")[1].split(")")[0]}
    assert llm_subset.label_llm_item(organic, None, {}, FakeRun())["status"] == "not_reproduced"


def test_llm_generation_resumes_and_stops_on_repeated_errors(items, tmp_path):
    out = tmp_path / "llm.jsonl"
    logs = []
    counts = llm_subset.generate_llm_subset(items, None, out, limit=4, run=FakeRun(), log=logs.append,
                                            sleep=lambda s: None)
    assert sum(counts.values()) == 4 and len(out.read_text().splitlines()) == 4
    assert logs[0].startswith("LLM subset:") and logs[1].startswith("[1/4] ")
    # resume: the 4 finished items are skipped
    logs.clear()
    llm_subset.generate_llm_subset(items, None, out, limit=2, run=FakeRun(), log=logs.append, sleep=lambda s: None)
    assert "4 already done" in logs[0] and len(out.read_text().splitlines()) == 6
    # three failed items in a row stop the run, nothing written for them
    logs.clear()
    llm_subset.generate_llm_subset(items, None, out, run=FakeRun(fail=lambda c: True), log=logs.append,
                                   sleep=lambda s: None)
    assert logs[-1].startswith("stopping: 3 errors in a row") and len(out.read_text().splitlines()) == 6


def test_fallback_items_are_retried_and_failed_clean_runs_never_cached(items, tmp_path):
    out = tmp_path / "llm.jsonl"
    # every run falls back: nothing is "done", and the clean run is not cached
    always = FakeRun(fallback=lambda c: True)
    counts = llm_subset.generate_llm_subset(items, None, out, limit=3, run=always, log=lambda m: None,
                                            sleep=lambda s: None)
    assert counts == {"llm_fallback": 3} and len(out.read_text().splitlines()) == 3
    sel = llm_subset.select_llm_items(items)[:3]
    groups = [i.group for i in sel]
    clean_runs = sum(1 for c in always.calls if not c["pipeline_kwargs"])
    assert clean_runs >= len(groups)  # a failed clean run is re-run per item, never reused
    # rerun with a working model: the 3 fallback records are dropped and retried
    logs = []
    llm_subset.generate_llm_subset(items, None, out, limit=3, run=FakeRun(), log=logs.append, sleep=lambda s: None)
    assert "3 earlier fallbacks will be retried" in logs[0]
    statuses = [json.loads(line)["status"] for line in out.read_text().splitlines()]
    assert len(statuses) == 3 and "llm_fallback" not in statuses


def test_fallback_reason_is_shown(items, tmp_path):
    logs = []
    llm_subset.generate_llm_subset(items, None, tmp_path / "x.jsonl", limit=1, run=FakeRun(fallback=lambda c: True),
                                   log=logs.append, sleep=lambda s: None)
    assert "llm_fallback" in logs[1] and "(llm_based_plan failed (TimeoutError())" in logs[1]


class FakeGenai:
    def __init__(self, errors):
        self.errors, self.models, self.calls = list(errors), self, 0

    def generate_content(self, **kwargs):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return "ok"


def test_paced_client_limits_calls_per_minute_and_retries_temporary_errors():
    now, slept = [0.0], []

    def sleep(s):
        slept.append(s)
        now[0] += s

    paced = llm_subset.PacedClient(FakeGenai([]), rpm=30, clock=lambda: now[0], sleep=sleep, log=lambda m: None)
    for _ in range(3):
        assert paced.models.generate_content(model="m", contents="x") == "ok"
    assert slept == [2.0, 2.0]  # 30/min -> one call every 2 s

    slept.clear()
    flaky = FakeGenai([RuntimeError("503 UNAVAILABLE: the model is overloaded"), TimeoutError("read timed out")])
    paced = llm_subset.PacedClient(flaky, clock=lambda: now[0], sleep=sleep, log=lambda m: None)
    assert paced.generate_content(model="m", contents="x") == "ok"
    assert flaky.calls == 3 and paced.retries == 2 and len(slept) == 2

    hard = llm_subset.PacedClient(FakeGenai([ValueError("400 INVALID_ARGUMENT")]), sleep=sleep, log=lambda m: None)
    with pytest.raises(ValueError):
        hard.generate_content(model="m", contents="x")  # not temporary: no retry


def test_committed_llm_subset_is_complete_and_clean(items):
    """data/eval/eval_v1_llm.jsonl (generated with Gemini, committed): every
    selected item present once, no fallbacks, labels consistent with how the
    item was built, and a recorded LLM trace for every labelled item."""
    path = llm_subset.DEFAULT_LLM_PATH
    if not path.exists():
        pytest.skip("LLM subset not generated")
    recs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    selected = {i.name: i for i in llm_subset.select_llm_items(items)}
    assert sorted(r["name"] for r in recs) == sorted(selected)
    assert all(r["status"] != "llm_fallback" for r in recs)
    for r in recs:
        for part in ("clean", "injected"):
            assert not (r.get(part) or {}).get("fallbacks"), r["name"]
        item = selected[r["name"]]
        assert r["split"] == "test" and r["query"] == item.query and r["faults"] == item.faults
        if r["status"] == "labelled":
            models = {n.get("model_used") for n in r["trace"]["nodes"]}
            assert any(m and m.startswith("gemini") for m in models), r["name"]  # really an LLM run
            if r["kind"] == "single":
                f = item.faults[0]
                assert r["expected_roots"] == [f["role"]] and r["expected_failure_types"] == {f["role"]: f["failure_type"]}
                assert r["injected"]["correct"] is False and r["clean"]["correct"] is True
            elif r["kind"] == "golden":
                assert r["expected_verdict"] == "not_failed" and r["clean"]["correct"] is True
