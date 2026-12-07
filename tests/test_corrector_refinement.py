"""CT-4.4.1 — LLM-corrector prompt v2: read-only data access (hidden state) and
no-compensation rules. No real LLM: a scripted model stands in."""
import json
import re

from causal_engine.blame import score_trace
from causal_engine.cases import CASES_BY_NAME, run_case
from causal_engine.llm_corrector import PROMPT_VERSION, LLMCorrector, build_prompt, read_only_context
from evaluation.dataset import load_eval_items


def _node(trace, role):
    return next(n for n in trace["nodes"] if n["agent_role"] == role)


def _trace(name):
    return run_case(CASES_BY_NAME[name])[0].to_dict()


def test_tool_caller_sees_the_order_record_for_the_planners_id():
    trace = _trace("injected-hallucinated-tool-arg-1")  # the fault forces order 1099
    node = _node(trace, "tool_caller")
    reads = read_only_context("tool_caller", node["input"])
    assert reads["order_record"]["order_id"] == "1042" and reads["order_record"]["order_total"] == 49.99
    prompt = build_prompt(node)
    assert "Data this agent reads" in prompt and '"order_total": 49.99' in prompt
    assert "1099" not in prompt.split("Agent's original output")[0]  # the fault value isn't in the reads
    assert "force_order_id" not in prompt


def test_unknown_ids_and_other_roles():
    assert read_only_context("tool_caller", {"order_id": "9999"}) == {
        "order_record": None, "lookup_error": "No such order_id: '9999'"}
    assert read_only_context("tool_caller", {"order_id": None}) is None
    trace = _trace("injected-stale-retrieval-1")
    for role in ("planner", "retriever", "critic", "executor"):  # return eligibility: no hidden reads
        assert read_only_context(role, _node(trace, role)["input"]) is None
        assert "Data this agent reads" not in build_prompt(_node(trace, role))


def test_no_compensation_rules():
    trace = _trace("injected-stale-retrieval-1")
    critic = build_prompt(_node(trace, "critic"))
    assert "IN YOUR INPUT" in critic and "retriever's job" in critic
    assert "never fill a gap" in critic
    assert "never answer the customer's question" in build_prompt(_node(trace, "executor"))
    assert PROMPT_VERSION == "corrector-v3"


class ReadingModel:
    """A scripted 'LLM' that corrects the tool caller the way a careful model
    would: the order id from the input, the amount from the order record in
    the prompt. For every other role it returns the original output."""

    def __init__(self):
        self.models = self
        self.prompts = []

    def generate_content(self, *, model, contents, config=None):
        self.prompts.append(contents)
        output = json.loads(contents.split("Agent's original output (JSON):")[1].split("The output MUST")[0])
        if "You are examining ONE agent: the tool_caller" in contents:
            reads = json.loads(contents.split("for the order id in its input):")[1].split("Agent's original")[0])
            record = reads["order_record"]
            output = dict(output, args={"order_id": record["order_id"], "amount": record["order_total"]},
                          result=None, error=None)
        return type("R", (), {"text": json.dumps(output), "usage_metadata": None})()


def test_refund_misses_become_attributable_when_the_amount_can_be_read():
    """The CT-4.3 refund misses: a wrong amount at the tool caller. With the
    order record in the prompt, a model that uses it fixes the call, so the
    replay turns the answer right and the tool caller is blamed."""
    item = next(i for i in load_eval_items() if i.split == "test" and i.kind == "single"
                and i.status == "labelled" and i.intent == "refund"
                and i.faults[0]["hook"] == "tool_caller.force_amount"
                and not isinstance(i.faults[0]["value"], str))
    case = item.as_test_case()
    trace = run_case(case)[0].to_dict()
    report = score_trace(trace, LLMCorrector(ReadingModel()), case)
    assert report.verdict == "root_cause" and report.root_causes == ["tool_caller"], item.name


def test_prompt_mentions_the_amount_source():
    prompt = build_prompt(_node(_trace("injected-schema-mismatch-1"), "tool_caller"))
    assert re.search(r"amount is the order's order_total", prompt)


def test_critic_reads_the_order_record_only_for_refunds():
    """v3 (CT-4.5.4): the critic checks a refund amount against order_total,
    which it reads internally; its corrector gets the same read."""
    refund = _node(_trace("injected-schema-mismatch-1"), "critic")
    reads = read_only_context("critic", refund["input"])
    assert reads["order_record"]["order_total"] == 49.99
    assert "Data this agent reads" in build_prompt(refund)
    stale = _node(_trace("injected-stale-retrieval-1"), "critic")  # return eligibility: no hidden read
    assert read_only_context("critic", stale["input"]) is None
