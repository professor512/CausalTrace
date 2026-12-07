"""
Held-out evaluation dataset — CausalTrace (CT-4.2.3–4.2.5)

    ds = build_eval_dataset()            # generate + run + label every item
    ds.write_jsonl(DEFAULT_EVAL_PATH)    # data/eval/eval_v1.jsonl (committed)
    items = load_eval_items(path)        # read it back (CT-4.3 metrics)

Decision (CT-4.2.1, docs/CausalTrace_Evaluation_Dataset.md): self-built, on
the toy pipeline, with an LLM-agent subset generated separately
(`scripts/build_eval_dataset.py --llm`).

Held out from the classifier's training grid (`classifier.scenarios`) by
construction (CT-4.2.5):

  * every query is a NEW phrasing: no eval query string occurs in the
    training grid, so every eval base query is a group the classifier never
    saw (tests/test_eval_dataset.py checks it);
  * fault values are new where the hook allows it (other invented order ids,
    other malformed / wrong amounts, other field cuts, other forced
    decisions); where it doesn't (3 policies, 5 query types) the value is
    reused and the fault is marked `seen_value`, so metrics can be split;
  * two-fault items, which the training grid has none of.

Labels (CT-4.2.4) never come from CausalTrace's own output (the training
data kept only runs the engine attributed correctly; doing that here would
grade the engine on runs pre-selected to be right):

  golden   expected verdict `not_failed`. If the clean pipeline already
           disagrees with the oracle, the whole base query is INVALID and
           dropped (nothing can be labelled on it).
  single   the hooked agent and the taxonomy label of the hook, by
           construction. If the answer is still right, the item is `masked`
           and its expected verdict is `not_failed` (a false-positive test).
  organic  a base query the CLEAN pipeline gets wrong (a real bug of the toy
           pipeline, no fault injected). Labelled by intervention: if
           forcing the oracle's document at the retriever makes the answer
           right, the retriever is the root cause (stale_retrieval). The
           reference corrector cannot fix these (it only strips hooks), so
           they evaluate the LLM corrector. The query's other variants stay
           dropped: their base answer is already wrong.
  multi    by FAULT REMOVAL, an intervention independent of CausalTrace's
           output correction: re-run with each subset of the faults removed;
           the minimal removals that make the answer right define the truth.
             only {a} fixes it          -> root_cause, roots [a]
             {a} and {b} each fix it    -> root_cause, roots [a, b] (both but-for causes)
             only {a, b} fixes it       -> joint_cause, roots [a, b]

Splits: by base query, ~30 % `dev` (CT-4.4 may tune on it) and ~70 % `test`
(reported once). Deterministic: same items, same order, same labels.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

_AGENTS = str(Path(__file__).resolve().parents[1] / "agents")
if _AGENTS not in sys.path:
    sys.path.insert(0, _AGENTS)

from causal_engine.cases import run_case  # noqa: E402
from classifier.scenarios import (  # noqa: E402
    ITEM_CATEGORY,
    ITEM_PHRASE,
    ORDER_IDS,
    POLICY_IDS,
    POLICY_TOPICS,
    QUERY_TYPES,
    UNKNOWN_ORDER_IDS,
    BaseQuery,
    days_since_order,
    expected_check,
    generate_scenarios,
)
from classifier.taxonomy import (  # noqa: E402
    CONTEXT_TRUNCATION,
    HALLUCINATED_TOOL_ARG,
    OTHER,
    SCHEMA_MISMATCH,
    STALE_RETRIEVAL,
)
from tool_caller import _ORDER_TABLE  # noqa: E402

EVAL_VERSION = "eval-v1"
DEFAULT_EVAL_PATH = Path(__file__).resolve().parents[1] / "data" / "eval" / "eval_v1.jsonl"
DEV_SHARE = 3  # out of 10 base queries go to `dev`

# ---------------------------------------------------------------------
# New phrasings (none of these strings occurs in classifier.scenarios).
# They keep the keywords the toy planner routes on; a phrasing the clean
# pipeline still gets wrong makes its base query INVALID (dropped, counted).
# ---------------------------------------------------------------------
EVAL_STATUS_TEMPLATES = (
    "Could you check the status of my order #{oid}?",
    "Where is my order #{oid}? It has been a while.",
    "Please track order #{oid} for me.",
)
EVAL_RETURN_TEMPLATES = (
    "Is it too late to return order #{oid} ({item_phrase})?",
    "Can I send back {item_phrase} from order #{oid}?",
    "Is {item_phrase} from order #{oid} eligible for a return?",
    "I bought {item_phrase} {days} days ago, order #{oid}. Can I return it?",
)
EVAL_REFUND_TEMPLATES = (
    "Give me my money back for order #{oid}.",
    "Can you refund order #{oid}? It doesn't work.",
)
EVAL_POLICY_TEMPLATES = (
    "What rules apply to returning {topic}?",
    "What is your return policy for {topic}?",
    "Explain the policies for {topic} returns.",
)


def eval_base_queries() -> list[BaseQuery]:
    out = []
    for oid in ORDER_IDS:
        item = _ORDER_TABLE[oid]["item"]
        fmt = {"oid": oid, "item_phrase": ITEM_PHRASE[item], "days": days_since_order(oid)}
        for i, t in enumerate(EVAL_STATUS_TEMPLATES):
            out.append(BaseQuery(f"eval:order_status:{oid}:e{i}", "order_status", t.format(**fmt), order_id=oid))
        for i, t in enumerate(EVAL_RETURN_TEMPLATES):
            out.append(BaseQuery(f"eval:return_eligibility:{oid}:e{i}", "return_eligibility", t.format(**fmt),
                                 order_id=oid))
        for i, t in enumerate(EVAL_REFUND_TEMPLATES):
            out.append(BaseQuery(f"eval:refund:{oid}:e{i}", "refund", t.format(**fmt), order_id=oid))
    for cat, topic in POLICY_TOPICS.items():
        for i, t in enumerate(EVAL_POLICY_TEMPLATES):
            out.append(BaseQuery(f"eval:policy_question:{cat}:e{i}", "policy_question", t.format(topic=topic),
                                 category=cat))
    return out


# ---------------------------------------------------------------------
# Faults
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class Fault:
    failure_type: str
    role: str
    key: str
    value: Any

    @property
    def hook(self) -> str:
        return f"{self.role}.{self.key}"


def _novel_order_ids(oid: str) -> list[str]:
    """Invented ids the training grid never used: digits swapped, a digit
    appended (a near miss of the real id)."""
    taken = set(ORDER_IDS) | set(UNKNOWN_ORDER_IDS) | {oid}
    swapped = oid[:-2] + oid[-1] + oid[-2]
    if swapped in taken:
        swapped = oid[:-1] + str((int(oid[-1]) + 3) % 10)
    return [v for v in (swapped, oid + "0") if v not in taken]


def _novel_bad_formats(total: float) -> list[str]:
    return [f"USD {total:.2f}", f"{total:.2f}$", f"approx. {total:.2f}"]


def _novel_wrong_amounts(total: float) -> list[float]:
    return [v for v in (round(total * 2, 2), round(total - 1, 2), 1.0) if v != total]


def _true_policy(bq: BaseQuery) -> str:
    if bq.intent == "policy_question":
        return POLICY_IDS[bq.category]
    return POLICY_IDS[ITEM_CATEGORY[_ORDER_TABLE[bq.order_id]["item"]]]


def single_faults(bq: BaseQuery) -> list[Fault]:
    """One fault per variant, through the fault-injection hooks
    (agents/stage_inputs.py), with taxonomy labels as in classifier.scenarios."""
    f: list[Fault] = []
    if bq.intent in ("order_status", "return_eligibility", "refund"):
        f += [Fault(HALLUCINATED_TOOL_ARG, "tool_caller", "force_order_id", v) for v in _novel_order_ids(bq.order_id)]
    if bq.intent == "refund":
        total = _ORDER_TABLE[bq.order_id]["order_total"]
        f += [Fault(SCHEMA_MISMATCH, "tool_caller", "force_amount", v) for v in _novel_bad_formats(total)]
        f += [Fault(HALLUCINATED_TOOL_ARG, "tool_caller", "force_amount", v) for v in _novel_wrong_amounts(total)]
    if bq.intent in ("return_eligibility", "policy_question"):
        f += [Fault(STALE_RETRIEVAL, "retriever", "force_policy_id", p)
              for p in POLICY_IDS.values() if p != _true_policy(bq)]
    if bq.intent == "return_eligibility":
        f += [Fault(CONTEXT_TRUNCATION, "critic", "truncate_fields", v)
              for v in (["status"], ["item"], ["order_date", "item", "status"])]
    if bq.intent == "refund":
        f += [Fault(CONTEXT_TRUNCATION, "critic", "truncate_fields", v)
              for v in (["status"], ["refund_amount", "order_id"])]
    drops = {
        "order_status": [["tool_result", "tool_error"]],
        "return_eligibility": [["reasoning"], ["decision", "category"]],
        "policy_question": [["category"], ["policy_text", "category"]],
        "refund": [["tool_result", "tool_error"], ["reasoning", "tool_error"]],
    }[bq.intent]
    f += [Fault(CONTEXT_TRUNCATION, "executor", "drop_context_fields", v) for v in drops]
    decisions = {"return_eligibility": ["refund_confirmed"], "refund": ["eligible", "not_eligible"]}.get(bq.intent, [])
    f += [Fault(OTHER, "executor", "force_decision", v) for v in decisions]
    f += [Fault(OTHER, "planner", "force_query_type", qt)
          for qt in QUERY_TYPES if qt not in (bq.intent, "refund")]
    return f


# Two faults on different agents. Each pair takes the first value of each hook
# for this base query, so the set stays small and every pair is reproducible.
PAIRS = {
    "return_eligibility": [("retriever.force_policy_id", "critic.truncate_fields"),
                           ("tool_caller.force_order_id", "critic.truncate_fields"),
                           ("planner.force_query_type", "retriever.force_policy_id"),
                           ("retriever.force_policy_id", "executor.force_decision")],
    "refund": [("tool_caller.force_amount", "critic.truncate_fields"),
               ("tool_caller.force_order_id", "executor.force_decision")],
    "order_status": [("tool_caller.force_order_id", "executor.drop_context_fields")],
    "policy_question": [("retriever.force_policy_id", "executor.drop_context_fields")],
}


def pair_faults(bq: BaseQuery) -> list[tuple[Fault, Fault]]:
    first: dict[str, Fault] = {}
    for f in single_faults(bq):
        first.setdefault(f.hook, f)
    return [(first[a], first[b]) for a, b in PAIRS[bq.intent] if a in first and b in first]


def _training_values() -> dict[str, set]:
    seen: dict[str, set] = {}
    for s in generate_scenarios():
        for k, v in s.pipeline_kwargs.items():
            seen.setdefault(f"{s.hook.split('.')[0]}.{k}", set()).add(json.dumps(v, sort_keys=True))
    return seen


# ---------------------------------------------------------------------
# Items and labels
# ---------------------------------------------------------------------
@dataclass
class EvalItem:
    name: str
    group: str
    split: str                 # dev | test
    kind: str                  # golden | single | multi | organic
    intent: str
    query: str
    correctness_check_type: str
    correctness_check_spec: dict
    faults: list = field(default_factory=list)     # [{role, key, hook, value, failure_type, seen_value}]
    order_id: Optional[str] = None
    category: Optional[str] = None
    # labels (CT-4.2.4)
    status: str = "pending"    # labelled | masked
    expected_verdict: Optional[str] = None          # not_failed | root_cause | joint_cause
    expected_roots: list = field(default_factory=list)
    expected_failure_types: dict = field(default_factory=dict)  # role -> taxonomy label
    label_method: str = ""
    minimal_removals: list = field(default_factory=list)       # multi: minimal fault-removal sets (roles)
    final_answer: Optional[str] = None

    @property
    def pipeline_kwargs(self) -> dict:
        return {f["key"]: f["value"] for f in self.faults}

    def as_test_case(self) -> dict:
        """The shape causal_engine expects (score_trace / run_case)."""
        roots = self.expected_roots
        return {
            "name": self.name,
            "category": "golden" if self.kind == "golden" else "injected_failure",
            "failure_type": self.faults[0]["failure_type"] if len(self.faults) == 1 else ("other" if self.faults else None),
            "query": self.query,
            "pipeline_kwargs": self.pipeline_kwargs,
            "correctness_check_type": self.correctness_check_type,
            "correctness_check_spec": self.correctness_check_spec,
            "ground_truth_blamed_node_role": roots[0] if len(roots) == 1 else None,
            "ground_truth_blamed_roles": list(roots),
        }

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "EvalItem":
        return cls(**d)


def split_of(group: str) -> str:
    return "dev" if int(hashlib.sha1(group.encode()).hexdigest(), 16) % 10 < DEV_SHARE else "test"


def _answer(trace_run) -> Optional[str]:
    out = trace_run.final_output or {}
    return out.get("response_text")


def _run(bq_item: EvalItem, faults: list[Fault]) -> tuple[bool, Optional[str]]:
    case = {"query": bq_item.query, "pipeline_kwargs": {f.key: f.value for f in faults},
            "correctness_check_type": bq_item.correctness_check_type,
            "correctness_check_spec": bq_item.correctness_check_spec}
    _, run, ok = run_case(case)
    return bool(ok), _answer(run)


def label_item(item: EvalItem, faults: list[Fault]) -> EvalItem:
    """Fill the labels by running the pipeline (deterministic agents)."""
    ok, answer = _run(item, faults)
    item.final_answer = answer
    if item.kind == "golden":
        item.status, item.expected_verdict, item.label_method = "labelled", "not_failed", "clean run, oracle-checked"
        return item
    if ok:  # the fault(s) did not change the outcome
        item.status, item.expected_verdict = "masked", "not_failed"
        item.label_method = "injected run still correct (masked fault)"
        return item
    item.status = "labelled"
    if item.kind == "single":
        f = faults[0]
        item.expected_verdict, item.expected_roots = "root_cause", [f.role]
        item.expected_failure_types = {f.role: f.failure_type}
        item.label_method = "by construction (the hooked agent)"
        return item

    # multi: minimal fault-removal sets that make the answer right
    fixes = []
    for size in range(1, len(faults) + 1):
        for removed in itertools.combinations(range(len(faults)), size):
            if any(set(m) <= set(removed) for m in fixes):
                continue  # not minimal
            kept = [f for i, f in enumerate(faults) if i not in removed]
            if _run(item, kept)[0]:
                fixes.append(removed)
    item.minimal_removals = [sorted(faults[i].role for i in m) for m in fixes]
    singles = [m for m in fixes if len(m) == 1]
    if singles:
        roots = sorted({faults[m[0]].role for m in singles}, key=lambda r: [f.role for f in faults].index(r))
        item.expected_verdict, item.expected_roots = "root_cause", roots
    else:
        item.expected_verdict = "joint_cause"
        item.expected_roots = [f.role for i, f in enumerate(faults) if any(i in m for m in fixes)]
    item.expected_failure_types = {f.role: f.failure_type for f in faults if f.role in item.expected_roots}
    item.label_method = "fault removal (minimal sets of removed faults that fix the answer)"
    return item


@dataclass
class EvalDataset:
    items: list
    dropped: list      # [{group, query, reason, clean_answer}]

    def summary(self) -> dict:
        def count(pred):
            return sum(1 for i in self.items if pred(i))
        by_type: dict[str, int] = {}
        for i in self.items:
            if i.kind == "single" and i.status == "labelled":
                t = i.faults[0]["failure_type"]
                by_type[t] = by_type.get(t, 0) + 1
        return {
            "version": EVAL_VERSION,
            "items": len(self.items),
            "base_queries": len({i.group for i in self.items if i.kind == "golden"}),  # clean run right
            "dropped_base_queries": len(self.dropped),
            "golden": count(lambda i: i.kind == "golden"),
            "organic": count(lambda i: i.kind == "organic"),
            "single_labelled": count(lambda i: i.kind == "single" and i.status == "labelled"),
            "single_masked": count(lambda i: i.kind == "single" and i.status == "masked"),
            "multi_labelled": count(lambda i: i.kind == "multi" and i.status == "labelled"),
            "multi_masked": count(lambda i: i.kind == "multi" and i.status == "masked"),
            "multi_joint": count(lambda i: i.expected_verdict == "joint_cause"),
            "multi_two_roots": count(lambda i: i.kind == "multi" and i.expected_verdict == "root_cause"
                                     and len(i.expected_roots) == 2),
            "single_by_failure_type": dict(sorted(by_type.items())),
            "unseen_value_faults": count(lambda i: i.kind == "single" and i.status == "labelled"
                                         and not i.faults[0]["seen_value"]),
            "dev": count(lambda i: i.split == "dev"),
            "test": count(lambda i: i.split == "test"),
        }

    def write_jsonl(self, path: Path = DEFAULT_EVAL_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            for item in self.items:
                fh.write(json.dumps(item.to_dict(), sort_keys=True) + "\n")


def load_eval_items(path: Path = DEFAULT_EVAL_PATH) -> list[EvalItem]:
    with open(path, encoding="utf-8") as fh:
        return [EvalItem.from_dict(json.loads(line)) for line in fh if line.strip()]


def _fault_dict(f: Fault, seen: dict[str, set]) -> dict:
    return {"role": f.role, "key": f.key, "hook": f.hook, "value": f.value, "failure_type": f.failure_type,
            "seen_value": json.dumps(f.value, sort_keys=True) in seen.get(f.hook, set())}


def _slug(value) -> str:
    text = "-".join(map(str, value)) if isinstance(value, list) else str(value)
    return "".join(c if c.isalnum() or c in ".-_" else "_" for c in text)


def _organic_item(bq: BaseQuery, common: dict) -> Optional[EvalItem]:
    """A clean-pipeline failure labelled by intervention: forcing the oracle's
    document at the retriever must make the answer right."""
    if bq.intent not in ("return_eligibility", "policy_question"):
        return None
    item = EvalItem(name=f"{bq.group}:organic", kind="organic", **common)
    fixed, _ = _run(item, [Fault(STALE_RETRIEVAL, "retriever", "force_policy_id", _true_policy(bq))])
    if not fixed:
        return None
    _, item.final_answer = _run(item, [])
    item.status, item.expected_verdict, item.expected_roots = "labelled", "root_cause", ["retriever"]
    item.expected_failure_types = {"retriever": STALE_RETRIEVAL}
    item.label_method = (f"organic: no fault injected; forcing the oracle's document "
                         f"({_true_policy(bq)}) at the retriever makes the answer right")
    return item


def build_eval_dataset() -> EvalDataset:
    seen = _training_values()
    items, dropped = [], []
    for bq in eval_base_queries():
        check_type, spec = expected_check(bq.intent, order_id=bq.order_id, category=bq.category)
        common = dict(group=bq.group, split=split_of(bq.group), intent=bq.intent, query=bq.query,
                      correctness_check_type=check_type, correctness_check_spec=spec,
                      order_id=bq.order_id, category=bq.category)
        golden = label_item(EvalItem(name=f"{bq.group}:golden", kind="golden", **common), [])
        clean_ok, clean_answer = _run(golden, [])
        if not clean_ok:
            organic = _organic_item(bq, common)
            dropped.append({"group": bq.group, "query": bq.query, "reason": "clean pipeline disagrees with the oracle",
                            "clean_answer": clean_answer, "organic_item": organic.name if organic else None})
            if organic:
                items.append(organic)
            continue
        items.append(golden)
        for f in single_faults(bq):
            item = EvalItem(name=f"{bq.group}:{f.hook}={_slug(f.value)}", kind="single",
                            faults=[_fault_dict(f, seen)], **common)
            items.append(label_item(item, [f]))
        for a, b in pair_faults(bq):
            item = EvalItem(name=f"{bq.group}:{a.hook}={_slug(a.value)}+{b.hook}={_slug(b.value)}", kind="multi",
                            faults=[_fault_dict(a, seen), _fault_dict(b, seen)], **common)
            items.append(label_item(item, [a, b]))
    names = [i.name for i in items]
    if len(names) != len(set(names)):  # pragma: no cover - guards the naming scheme
        raise AssertionError("eval item names are not unique")
    return EvalDataset(items=items, dropped=dropped)


__all__ = ["DEFAULT_EVAL_PATH", "EVAL_VERSION", "EvalDataset", "EvalItem", "Fault", "build_eval_dataset",
           "eval_base_queries", "label_item", "load_eval_items", "pair_faults", "single_faults", "split_of"]
