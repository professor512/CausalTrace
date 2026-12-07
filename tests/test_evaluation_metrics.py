"""CT-4.3 — evaluation metrics, baselines, the LLM-corrector runner (with a
stand-in corrector) and the blind human-evaluation kit."""
import csv
import json

import pytest

from causal_engine.intervention import ReferenceCorrector
from evaluation import human_eval
from evaluation.dataset import load_eval_items
from evaluation.llm_corrector_eval import load_results, run_llm_corrector, select_sample
from evaluation.metrics import (
    ItemResult,
    attribution,
    baseline_metrics,
    baseline_prediction,
    classifier_metrics,
    evaluate,
    is_exact,
    is_top1,
    majority_role,
    mcnemar_p,
    summarize,
    wilson,
)


@pytest.fixture(scope="module")
def items():
    return load_eval_items()


def R(**kw) -> ItemResult:
    base = dict(name="x", source="deterministic", kind="single", split="test", intent="refund",
                hook="tool_caller.force_amount", seen_value=False, expected_verdict="root_cause",
                expected_roots=["tool_caller"], expected_failure_types={"tool_caller": "schema_mismatch"},
                verdict="root_cause", root_causes=["tool_caller"], primary="tool_caller",
                blame={"tool_caller": 1.0}, predicted_types={"tool_caller": ["schema_mismatch", 0.99]},
                roles=["planner", "tool_caller", "critic", "executor"], seconds=0.01, n_corrections=4,
                n_replays=1, token_usage=None, corrector="reference", outputs={})
    base.update(kw)
    return ItemResult(**base)


# ---------------------------------------------------------------- statistics
def test_wilson_and_mcnemar():
    w = wilson(469, 469)
    assert w["rate"] == 1.0 and 0.99 < w["lo"] < 1.0 and w["hi"] == 1.0
    w = wilson(5, 10)
    assert w["lo"] == pytest.approx(0.2366, abs=1e-3) and w["hi"] == pytest.approx(0.7634, abs=1e-3)
    assert wilson(0, 0)["rate"] is None
    assert mcnemar_p(0, 0) is None
    assert mcnemar_p(10, 0) == pytest.approx(2 / 1024)
    assert mcnemar_p(5, 5) == 1.0


# ---------------------------------------------------------------- attribution + classifier
def test_attribution_counts_top1_exact_false_alarms_and_joints():
    rs = [
        R(),                                                                              # hit, exact
        R(primary="critic", root_causes=["critic"]),                                       # miss
        R(expected_verdict="joint_cause", expected_roots=["tool_caller", "executor"], verdict="root_cause",
          root_causes=["tool_caller"]),                                                    # top-1, not exact
        R(expected_verdict="joint_cause", expected_roots=["tool_caller", "executor"], verdict="joint_cause",
          root_causes=["executor", "tool_caller"]),                                         # joint found
        R(expected_verdict="not_failed", expected_roots=[], verdict="not_failed", root_causes=[], primary=None),
        R(expected_verdict="not_failed", expected_roots=[], verdict="root_cause"),          # false alarm
        R(verdict="unattributed", root_causes=[], primary=None),                           # no attribution
    ]
    a = attribution(rs)
    assert a["failed_items"] == 5
    assert (a["top1"]["k"], a["exact"]["k"], a["joint_recall"]["k"], a["joint_recall"]["n"]) == (3, 2, 1, 2)
    assert (a["false_positive"]["k"], a["false_positive"]["n"], a["no_attribution"]) == (1, 2, 1)
    assert is_top1(rs[2]) and not is_exact(rs[2])


def test_classifier_metrics_conditional_and_end_to_end():
    rs = [R(), R(predicted_types={"tool_caller": ["hallucinated_tool_arg", 0.6]}),
          R(predicted_types={}, primary="critic", root_causes=["critic"])]  # root missed: not classified
    c = classifier_metrics(rs)
    assert c["conditional"]["n"] == 2 and c["conditional"]["accuracy"]["k"] == 1
    assert c["end_to_end"]["n"] == 3 and c["end_to_end"]["accuracy"]["k"] == 1
    per = c["conditional"]["per_class"]
    assert per["schema_mismatch"]["recall"] == 0.5 and per["hallucinated_tool_arg"]["precision"] == 0.0


# ---------------------------------------------------------------- baselines
def test_baselines_use_only_the_trace():
    r = R(outputs={"planner": {}, "tool_caller": {"error": "issue_refund expected numeric amount"},
                   "critic": {"used_fallback": False}, "executor": {}})
    assert baseline_prediction("last_agent", r) == "executor"
    assert baseline_prediction("first_agent", r) == "planner"
    assert baseline_prediction("random_agent", r) == 0.25
    assert baseline_prediction("log_heuristic", r) == "tool_caller"
    assert baseline_prediction("log_heuristic", R(outputs={"tool_caller": {"result": {"x": 1}}})) == "executor"
    assert baseline_prediction("majority_role", r, "critic") == "critic"
    assert baseline_prediction("majority_role", r, "retriever") == "executor"  # not in this trace
    assert majority_role([R(split="dev"), R(split="dev"), R(split="test", expected_roots=["critic"])]) == "tool_caller"
    m = baseline_metrics([r], "tool_caller")
    assert m["causaltrace"]["k"] == 1 and m["log_heuristic"]["k"] == 1 and m["last_agent"]["k"] == 0


# ---------------------------------------------------------------- end to end on the real dev split
def test_reference_corrector_on_the_dev_split(items):
    """Regression guard for the engine on held-out items (dev: ~170 items, seconds)."""
    results = evaluate([i for i in items if i.split == "dev"])
    s = summarize(results, split="dev")
    a = s["attribution"]
    assert a["top1"]["rate"] == 1.0 and a["false_positive"]["k"] == 0
    assert a["exact"]["rate"] > 0.95
    assert s["classifier"]["conditional"]["accuracy"]["rate"] > 0.9
    b = s["baselines"]
    assert b["causaltrace"]["rate"] > max(b[k]["rate"] for k in ("last_agent", "first_agent", "log_heuristic"))
    assert all(r.n_corrections >= len(r.roles) for r in results)


# ---------------------------------------------------------------- LLM corrector (stand-in, no LLM)
def test_llm_corrector_sample_and_resume(items, tmp_path):
    llm_records = []
    chosen, recs = select_sample(items, llm_records)
    assert chosen == select_sample(items, llm_records)[0]
    kinds = [i.kind for i in chosen]
    assert kinds.count("organic") == 5 and "multi" in kinds and "golden" in kinds
    assert all(i.split == "test" for i in chosen if i.kind != "organic")
    out = tmp_path / "llm_corrector.jsonl"
    logs = []
    counts = run_llm_corrector(items, llm_records, None, out, limit=3, log=logs.append,
                               corrector_factory=ReferenceCorrector)
    assert counts["done"] == 3 and len(load_results(out)) == 3
    assert logs[0].endswith("3 to run") and " ok " in logs[1]
    run_llm_corrector(items, llm_records, None, out, limit=2, log=logs.append, corrector_factory=ReferenceCorrector)
    names = [r["name"] for r in load_results(out)]
    assert len(names) == 5 == len(set(names))
    assert ItemResult.from_dict(load_results(out)[0]).name == names[0]


# ---------------------------------------------------------------- human evaluation kit (4.3.3)
@pytest.fixture(scope="module")
def kit(items):
    return human_eval.build_kit(items, {"template": human_eval.template_explainer(),
                                        "copy": human_eval.template_explainer()}, log=lambda m: None)


def test_kit_sample_and_blinding(items, kit):
    sel = human_eval.select_items(items)
    assert len(sel) == 24 and all(i.split == "test" for i in sel)
    assert {i.kind for i in sel} == {"single", "multi", "golden"} and any(i.status == "masked" for i in sel)
    entries = kit["entries"]
    assert len(entries) == 48 and len({e["blind_id"] for e in entries}) == 48
    sheet = human_eval.render_sheet(entries)
    for e in entries:  # nothing in the sheet says which run or which generator
        assert e["item"] not in sheet
    assert "template" not in sheet.lower() and "eval:" not in sheet
    assert human_eval.digest(entries) == human_eval.digest(
        human_eval.build_kit(items, {"template": human_eval.template_explainer()}, log=lambda m: None)["entries"])


def test_summary_unblinds_and_measures_agreement(kit, tmp_path):
    key = kit["key"]
    ids = sorted(key)[:4]

    def write(name, scores):
        p = tmp_path / f"scores_{name}.csv"
        with open(p, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(human_eval.SCORE_COLUMNS)
            for b, (a, g, c, claim) in zip(ids, scores):
                w.writerow([b, a, g, c, claim, "", ""])
        return p

    p1 = write("ana", [(5, 5, 4, ""), (4, 4, 4, ""), (5, 5, 5, ""), (2, 1, 3, "the critic caused it")])
    p2 = write("raj", [(5, 4, 4, ""), (4, 4, 5, ""), (3, 5, 5, ""), (2, 2, 3, "")])
    rows = human_eval.read_scores([p1, p2])
    assert len(rows) == 8 and {r["reviewer"] for r in rows} == {"ana", "raj"}
    s = human_eval.summarize(rows, key)
    assert set(s["generators"]) <= {"template", "copy"} and s["scored"] == 8
    total = sum(g["n_scores"] for g in s["generators"].values())
    assert total == 8
    a = s["agreement"]
    assert a["pairs"] == 12 and a["exact"] == pytest.approx(8 / 12) and a["within_1"] == pytest.approx(11 / 12)
    text = human_eval.render_summary(s)
    assert "Agreement between reviewers: exact 67%" in text and "the critic caused it" in text
    json.dumps(s)  # serialisable


def test_llm_explainer_uses_the_requested_model():
    from types import SimpleNamespace

    seen = []

    class Client:
        def __init__(self):
            self.models = self

        def generate_content(self, *, model, contents, config=None):
            seen.append(model)
            raise RuntimeError("400 INVALID_ARGUMENT")  # not temporary: the explainer falls back to the template

    exp = human_eval.llm_explainer(Client(), model="gemini-3.5-flash-lite")(
        {"verdict": "not_failed", "original_correct": True})
    assert seen and set(seen) == {"gemini-3.5-flash-lite"}
    assert SimpleNamespace(**exp.to_dict()).generator in ("template", "llm")


# ---------------------------------------------------------------- quota and provider errors never become results
class _Corrector:
    """Stand-in corrector: `fail` decides what happens on correct()."""

    strategy = "fake-llm"

    def __init__(self, fail):
        self.fail = fail

    def correct(self, node, trace=None):
        exc = self.fail(node)
        if exc is not None:
            raise exc
        return ReferenceCorrector().correct(node, trace)


def test_daily_quota_stops_the_run_without_saving(items, tmp_path):
    from evaluation.llm_subset import QuotaExhausted

    out = tmp_path / "llm_corrector.jsonl"
    logs = []
    counts = run_llm_corrector(items, [], None, out, limit=3, log=logs.append,
                               corrector_factory=lambda: _Corrector(lambda n: QuotaExhausted("wait 22.2 h")))
    assert counts.get("stopped_quota") == 1 and counts["done"] == 0 and not out.exists()
    assert "STOPPED" in logs[1] and "resumes here" in logs[2] and len(logs) == 3


def test_provider_errors_inside_corrections_are_not_saved(items, tmp_path):
    from causal_engine.intervention import CorrectionError

    out = tmp_path / "llm_corrector.jsonl"
    logs = []
    broken = _Corrector(lambda n: CorrectionError("attempt 1: LLM call failed: 503 UNAVAILABLE")
                        if n["agent_role"] == "planner" else None)
    counts = run_llm_corrector(items, [], None, out, limit=2, log=logs.append, corrector_factory=lambda: broken)
    assert counts["done"] == 0 and counts["errors"] == 2 and not load_results(out)
    assert all("NOT SAVED" in m for m in logs[1:])
    # a schema failure of the model itself IS a real result and is kept
    model_fail = _Corrector(lambda n: CorrectionError("attempt 1: response is not a JSON object")
                            if n["agent_role"] == "planner" else None)
    assert run_llm_corrector(items, [], None, out, limit=1, log=logs.append,
                             corrector_factory=lambda: model_fail)["done"] == 1


def test_paced_client_stops_on_a_daily_quota_hint():
    from evaluation.llm_subset import PacedClient, QuotaExhausted

    class Quota:
        def __init__(self):
            self.models = self

        def generate_content(self, **kw):
            raise RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 79991.5s. retryDelay: '79991s'")

    slept = []
    with pytest.raises(QuotaExhausted, match="22.2 h"):
        PacedClient(Quota(), sleep=slept.append, log=lambda m: None).generate_content(model="m", contents="x")
    assert slept == []  # never waits a day
    assert not issubclass(QuotaExhausted, Exception)  # agents' `except Exception` can't swallow it


def test_same_name_in_both_sources_is_run_twice(items, tmp_path):
    """An LLM-agent trace named like a sampled dataset item must not be skipped
    once the dataset item is done (and vice versa)."""
    chosen, _ = select_sample(items, [])
    twin = chosen[0]
    record = {"name": twin.name, "status": "labelled", "expected_verdict": "root_cause", "kind": twin.kind,
              "split": "test", "intent": twin.intent, "query": twin.query, "faults": twin.faults,
              "correctness_check_type": twin.correctness_check_type,
              "correctness_check_spec": twin.correctness_check_spec, "expected_roots": twin.expected_roots,
              "expected_failure_types": twin.expected_failure_types,
              "trace": __import__("causal_engine.cases", fromlist=["run_case"]).run_case(twin.as_test_case())[0].to_dict()}
    out = tmp_path / "llm_corrector.jsonl"
    run_llm_corrector(items, [record], None, out, limit=1, log=lambda m: None, corrector_factory=ReferenceCorrector)
    logs = []
    run_llm_corrector(items, [record], None, out, log=logs.append, corrector_factory=ReferenceCorrector)
    keys = [(r["source"], r["name"]) for r in load_results(out)]
    assert ("deterministic", twin.name) in keys and ("llm_trace", twin.name) in keys
    assert len(keys) == len(set(keys))


def test_a_rejected_key_stops_the_run_with_the_real_message():
    from evaluation.llm_subset import KeyRejected, PacedClient

    class Rejected:
        def __init__(self):
            self.models = self

        def generate_content(self, **kw):
            raise RuntimeError("400 INVALID_ARGUMENT. {'error': {'message': 'API key not valid. Please pass a "
                               "valid API key.', 'status': 'INVALID_ARGUMENT', 'reason': 'API_KEY_INVALID'}}")

    with pytest.raises(KeyRejected, match="API key not valid"):
        PacedClient(Rejected(), sleep=lambda s: None, log=lambda m: None).generate_content(model="m", contents="x")

    logs = []

    class Bad:
        def __init__(self):
            self.models = self

        def generate_content(self, **kw):
            raise RuntimeError("400 INVALID_ARGUMENT: model 'gemini-x' not found")

    with pytest.raises(RuntimeError):
        PacedClient(Bad(), sleep=lambda s: None, log=logs.append).generate_content(model="m", contents="x")
    assert logs and "not retried" in logs[0] and "gemini-x" in logs[0]


# ---------------------------------------------------------------- CT-4.4.1 refined re-run
def _stored(name, source="deterministic", expected=("tool_caller",), verdict="root_cause", roots=("tool_caller",),
            primary="tool_caller", exp_verdict="root_cause"):
    return {"name": name, "source": source, "expected_verdict": exp_verdict, "expected_roots": list(expected),
            "verdict": verdict, "root_causes": list(roots), "primary": primary}


def test_refined_targets_take_every_miss_and_shared_run_plus_controls():
    from evaluation.llm_corrector_eval import refined_targets

    prev = [_stored("m1", verdict="unattributed", roots=(), primary=None),
            _stored("m2", roots=("critic",), primary="critic"),
            _stored("s1", roots=("tool_caller", "critic")),
            _stored("ok", exp_verdict="not_failed", expected=(), verdict="not_failed", roots=(), primary=None)]
    prev += [_stored(f"h{i}", source="llm_trace" if i % 2 else "deterministic") for i in range(20)]
    t = refined_targets(prev, control=6)
    groups = {}
    for k, g in t.items():
        groups.setdefault(g, []).append(k)
    assert sorted(k[1] for k in groups["miss"]) == ["m1", "m2"] and [k[1] for k in groups["shared"]] == ["s1"]
    assert len(groups["control"]) == 6 and {k[0] for k in groups["control"]} == {"deterministic", "llm_trace"}
    assert ("deterministic", "ok") not in t
    assert refined_targets(prev, control=6) == t  # deterministic


def test_refined_section_compares_the_same_runs():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("run_evaluation", Path("scripts/run_evaluation.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    v1 = [_stored("m1", verdict="unattributed", roots=(), primary=None),
          _stored("s1", roots=("tool_caller", "critic")), _stored("h1")]
    v2 = [_stored("m1"), _stored("s1"), _stored("h1", roots=("critic",), primary="critic")]
    text = "\n".join(mod.render_refined(v2, v1))
    assert "| miss | 1 | 0 -> 1 | 0 -> 1 | 0 -> 0 | 1 -> 0 |" in text
    assert "| shared | 1 | 1 -> 1 | 0 -> 1 | 1 -> 0 | 0 -> 0 |" in text
    assert "| hit | 1 | 1 -> 0 |" in text and "Top-1 changes: 1 fixed, 1 broken" in text
    assert "Not run yet" in "\n".join(mod.render_refined([], v1))


def test_committed_summary_has_no_wall_clock_numbers(items):
    s = summarize(evaluate([i for i in items if i.split == "dev"][:20]), split="dev", timings=False)
    assert not any(k.startswith("seconds") for k in s["cost"])
    assert all(not any(kk.startswith("seconds") for kk in v) for v in s["cost"]["by_trace_length"].values())
