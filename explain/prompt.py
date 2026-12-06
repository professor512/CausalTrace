"""
Prompt template for the explanation generator — CausalTrace (CT-3.2.1)

    prompt = build_prompt(facts)            # facts: explain.facts.build_facts(report)

The prompt contains the fact sheet and nothing else from the run: no query,
no agent inputs or outputs, no corrected outputs, no logs. Each fact is
listed with its id, its value and what it means; the model must answer in
JSON where every sentence lists the ids it relies on, which is what
`explain.guardrails` checks.

PROMPT_VERSION is stored with every explanation; bump it whenever the
template or the fact whitelist changes, so eval results stay attributable.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from explain.facts import describe

PROMPT_VERSION = "explain-v1"

_TEMPLATE = """\
You write the root-cause explanation for one failed run of a multi-agent \
customer-support pipeline. Its agents run in this order: planner, retriever, \
tool caller, critic, executor.

You are given ONLY the result of a counterfactual causal test. For each agent, \
its output was replaced by a corrected one (one agent at a time), the rest of \
the pipeline was re-run, and the final answer was checked again. Blame is the \
share of the failure attributed to each agent.

FACTS (the only things you may state). Format: id = value  (meaning)
{facts}

Write 2 to 4 short sentences for a developer:
1. Say whether the final answer was wrong and which agent(s) the causal test \
identifies as the root cause, or that it identified none.
2. Give the evidence: what happened to the final answer when that agent alone \
was corrected (or, for a joint cause, when they were corrected together), and \
its blame.
3. If a failure type was predicted, name it, say what it means, and give its \
confidence.
4. Optionally, one sentence about the other agents' blame.

RULES (a checker rejects any sentence that breaks one):
- Each sentence lists in "fields" the ids of ALL the facts it relies on.
- State only what the facts say. Do not guess what the customer asked, what \
any agent output, what data, policy or tool was involved, why the model \
behaved as it did, or how to fix it.
- Every number you write must be a fact value. Blame and confidence may be \
written as whole percentages (0.5 -> 50%).
- Name agents as: planner, retriever, tool caller, critic, executor.
- Only call an agent a cause if its blame is above 0. If the verdict is \
unattributed, inconclusive or not_failed, do not name any agent as a cause.
- Name failure types only as given by a predicted-type fact.
- Do not put fact ids, quotes or markdown in the sentence text.

Reply with JSON only, in exactly this shape:
{{"sentences": [{{"text": "...", "fields": ["verdict", "primary_root_cause"]}}]}}
"""

_RETRY_SUFFIX = """

Your previous reply was rejected by the checker:
{violations}
Rewrite the whole reply so that every sentence passes. Reply with JSON only."""


def _render_value(v: Any) -> str:
    if isinstance(v, float):
        return repr(round(v, 4))
    return json.dumps(v)


def render_facts(facts: Mapping[str, Any]) -> str:
    lines = []
    for fid, value in facts.items():
        meaning = describe(fid)
        lines.append(f"- {fid} = {_render_value(value)}" + (f"  ({meaning})" if meaning else ""))
    return "\n".join(lines)


def build_prompt(facts: Mapping[str, Any]) -> str:
    return _TEMPLATE.format(facts=render_facts(facts))


def retry_prompt(facts: Mapping[str, Any], violations: list) -> str:
    listed = "\n".join(f"- {v}" for v in violations[:12])
    return build_prompt(facts) + _RETRY_SUFFIX.format(violations=listed)


__all__ = ["PROMPT_VERSION", "build_prompt", "render_facts", "retry_prompt"]
