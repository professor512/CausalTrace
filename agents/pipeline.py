"""
Pipeline orchestrator — CausalTrace toy pipeline (CT-1.1.6)

Role:
    Wires the 5 toy-pipeline agents (planner -> retriever -> tool_caller ->
    critic -> executor) into a single sequential run, callable end-to-end
    with one function call, per CausalTrace_System_Architecture.md §2's
    pipeline flow diagram:

        planner -> retriever -> tool_caller -> critic -> executor

    Each agent already exposes a plain-dict-in/plain-dict-out interface
    (`*_agent(input_data)`), designed in each module's docstring specifically
    so a decorator/context-manager instrumentation wrapper (CT-1.2.1) can
    later be dropped around every call without changing this orchestrator.
    This file is the "unwrapped" version of that end-to-end run.

Design notes tying this to other project docs:
    - Conditional routing (skip retriever/tool_caller when not needed)
      matches the flows already worked out in each agent's own `__main__`
      demo block (run_golden helpers in critic.py / executor.py) — this
      module is the single, reusable place that logic now lives, instead
      of being copy-pasted per file.
    - `run_pipeline`'s four `force_*`/`truncate_*` keyword arguments are
      exactly the CT-1.1.8–CT-1.1.11 failure-injection hooks already built
      into retriever.py (`force_policy_id`), tool_caller.py
      (`force_order_id`, `force_amount`), and critic.py
      (`truncate_fields`). This orchestrator is the single call site that
      wires them to the right node, per each agent's own docstring
      ("the pipeline orchestrator (CT-1.1.6) injects this without the
      agent needing any failure-aware branching logic of its own").
    - `PipelineRun.steps` records `agent_role` + `sequence_index` +
      input/output per node, deliberately shaped like
      `CausalTrace_Data_Model.md` §5's `Node` fields (minus storage/timing
      concerns, which are CT-1.2.*/CT-1.3.* work) — so wrapping this
      orchestrator with real instrumentation later is a mechanical change,
      not a redesign.
    - `final_output` is `executor_agent`'s return value verbatim, matching
      `Run.final_output` in the data model (CausalTrace_Data_Model.md §4).
    - This module does NOT implement correctness-checking against
      `TestCase.correctness_check_type` (CT-1.1.7's golden test harness is
      separate, later work) — it only guarantees the pipeline is runnable
      end-to-end and returns a well-formed trace-shaped result.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Optional

from critic import critic_agent
from executor import executor_agent
from planner import planner_agent
from retriever import retriever_agent
from tool_caller import tool_caller_agent


# --------------------------------------------------------------------------
# Fixed sequential agent order for v1 (CausalTrace_Data_Model.md §5:
# "sequence_index ... 0-4 for v1's fixed sequential pipeline"). Kept here as
# the single source of truth for ordering; retriever/tool_caller may be
# skipped per-run (see _run_steps), but their *position* in this ordering
# never changes.
# --------------------------------------------------------------------------
AGENT_SEQUENCE = ("planner", "retriever", "tool_caller", "critic", "executor")


@dataclass
class Step:
    """One agent call within a pipeline run. Shaped after
    CausalTrace_Data_Model.md §5's `Node` (agent_role, sequence_index,
    input, output) — timestamps/latency/token_usage are intentionally
    omitted here since those are instrumentation-layer concerns (CT-1.2.2),
    not orchestration concerns."""

    agent_role: str
    sequence_index: int
    input: dict
    output: dict

    def to_dict(self) -> dict:
        return {
            "agent_role": self.agent_role,
            "sequence_index": self.sequence_index,
            "input": self.input,
            "output": self.output,
        }


@dataclass
class PipelineRun:
    """Full result of one end-to-end pipeline run."""

    raw_query: str
    steps: list[Step] = field(default_factory=list)
    final_output: dict = field(default_factory=dict)

    def step(self, agent_role: str) -> Optional[Step]:
        """Convenience accessor: the Step for a given agent_role, or None if
        that agent was skipped this run (e.g. retriever on an order-status
        query, tool_caller on a policy-only query)."""
        for s in self.steps:
            if s.agent_role == agent_role:
                return s
        return None

    def to_dict(self) -> dict:
        return {
            "raw_query": self.raw_query,
            "steps": [s.to_dict() for s in self.steps],
            "final_output": self.final_output,
        }


def run_pipeline(
    query: str,
    *,
    order_amounts: Optional[dict] = None,
    llm_client: Any = None,
    # --- CT-1.1.8: hallucinated tool argument (tool_caller) -------------
    force_order_id: Optional[str] = None,
    # --- CT-1.1.9: schema mismatch (tool_caller) -------------------------
    force_amount: Optional[Any] = None,
    # --- CT-1.1.10: stale retrieval (retriever) --------------------------
    force_policy_id: Optional[str] = None,
    # --- CT-1.1.11: context truncation (critic) --------------------------
    truncate_fields: Optional[list[str]] = None,
) -> PipelineRun:
    """Run the full 5-agent toy pipeline end-to-end for one customer query.

    Golden path (no kwargs beyond `query`) reproduces exactly the flows
    already validated in each agent's own `__main__` demo
    (planner -> [retriever] -> [tool_caller] -> critic -> executor, with
    retriever/tool_caller conditionally skipped per planner's routing
    decision).

    The four injection kwargs are the CT-1.1.8–CT-1.1.11 failure-injection
    hooks, passed straight through to the one node each scenario corrupts:
        - `force_order_id`   -> tool_caller.call_tool
        - `force_amount`     -> tool_caller.call_tool
        - `force_policy_id`  -> retriever.keyword_based_retrieve
        - `truncate_fields`  -> critic.critic_agent

    Passing none of them runs the pipeline correctly end-to-end; passing
    exactly one reproduces the corresponding scenario from
    CausalTrace_Toy_Pipeline_Test_Cases.md §3.
    """
    run = PipelineRun(raw_query=query)
    idx = 0

    # 1. planner — always runs
    planner_out = planner_agent({"query": query}, llm_client=llm_client)
    run.steps.append(Step("planner", idx, {"query": query}, planner_out))
    idx += 1

    # 2. retriever — conditional on planner's routing decision
    retriever_out: Optional[dict] = None
    if planner_out["needs_policy_lookup"]:
        retriever_input = {"raw_query": planner_out["raw_query"]}
        if force_policy_id is not None:
            retriever_input["force_policy_id"] = force_policy_id
        retriever_out = retriever_agent(retriever_input)
        run.steps.append(Step("retriever", idx, retriever_input, retriever_out))
    idx += 1  # position reserved even if skipped, per AGENT_SEQUENCE

    # 3. tool_caller — conditional on planner's routing decision
    tool_out: Optional[dict] = None
    if planner_out["needs_order_lookup"]:
        tool_input = dict(planner_out)
        if order_amounts is not None:
            tool_input["order_amounts"] = order_amounts
        if force_order_id is not None:
            tool_input["force_order_id"] = force_order_id
        if force_amount is not None:
            tool_input["force_amount"] = force_amount
        tool_out = tool_caller_agent(tool_input)
        run.steps.append(Step("tool_caller", idx, tool_input, tool_out))
    idx += 1

    # 4. critic — always runs
    critic_input = {
        **planner_out,
        "policy_id": retriever_out["policy_id"] if retriever_out else None,
        "category": retriever_out["category"] if retriever_out else None,
        "tool_result": tool_out["result"] if tool_out else None,
        "tool_error": tool_out["error"] if tool_out else None,
    }
    critic_out = critic_agent(critic_input, truncate_fields=truncate_fields)
    run.steps.append(Step("critic", idx, critic_input, critic_out))
    idx += 1

    # 5. executor — always runs
    executor_input = {
        **planner_out,
        "decision": critic_out["decision"],
        "reasoning": critic_out["reasoning"],
        "tool_result": tool_out["result"] if tool_out else None,
        "tool_error": tool_out["error"] if tool_out else None,
        "policy_text": retriever_out["policy_text"] if retriever_out else None,
    }
    executor_out = executor_agent(executor_input)
    run.steps.append(Step("executor", idx, executor_input, executor_out))

    run.final_output = executor_out
    return run


if __name__ == "__main__":
    # Golden cases (CausalTrace_Toy_Pipeline_Test_Cases.md §2)
    golden_queries = [
        "Where's my order #1042?",  # golden-1
        "Can I return order #1042, a blender bought 10 days ago?",  # golden-2
        "Can I return order #1055, headphones bought 20 days ago?",  # golden-3
        "What's your return policy on gift cards?",  # golden-4
        "Refund order #1042, I already confirmed eligibility.",  # golden-5
    ]
    print("=== Golden cases ===")
    for q in golden_queries:
        run = run_pipeline(q)
        print(json.dumps({"query": q, "final_output": run.final_output}, indent=2))

    print("\n=== Injected failure scenarios ===")

    # CT-1.1.8 — hallucinated tool argument
    run = run_pipeline("Where's my order #1042?", force_order_id="1099")
    print(json.dumps({"scenario": "injected-hallucinated-tool-arg-1", "final_output": run.final_output}, indent=2))

    # CT-1.1.9 — schema mismatch
    run = run_pipeline(
        "Refund order #1042, I already confirmed eligibility.",
        force_amount="49.99 dollars",
    )
    print(json.dumps({"scenario": "injected-schema-mismatch-1", "final_output": run.final_output}, indent=2))

    # CT-1.1.10 — stale retrieval
    run = run_pipeline(
        "Can I return order #1055, headphones bought 20 days ago?",
        force_policy_id="standard_30_day",
    )
    print(json.dumps({"scenario": "injected-stale-retrieval-1", "final_output": run.final_output}, indent=2))

    # CT-1.1.11 — context truncation
    run = run_pipeline(
        "Can I return order #1042, a blender bought 10 days ago?",
        truncate_fields=["order_date", "status"],
    )
    print(json.dumps({"scenario": "injected-context-truncation-1", "final_output": run.final_output}, indent=2))
