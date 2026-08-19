# tests/test_pipeline.py
from planner import planner_agent
from retriever import retriever_agent
from tool_caller import tool_caller_agent
from critic import critic_agent
from executor import executor_agent

def run(query, **overrides):
    planner_out = planner_agent({"query": query})
    retriever_out = retriever_agent({
        "raw_query": planner_out["raw_query"],
        "force_policy_id": overrides.get("force_policy_id"),
    }) if planner_out["needs_policy_lookup"] else None
    tool_out = tool_caller_agent({
        **planner_out,
        "force_order_id": overrides.get("force_order_id"),
        "force_amount": overrides.get("force_amount"),
    }) if planner_out["needs_order_lookup"] else None
    critic_out = critic_agent({
        **planner_out,
        "policy_id": retriever_out["policy_id"] if retriever_out else None,
        "category": retriever_out["category"] if retriever_out else None,
        "tool_result": tool_out["result"] if tool_out else None,
        "tool_error": tool_out["error"] if tool_out else None,
    }, truncate_fields=overrides.get("truncate_fields"))
    return executor_agent({
        **planner_out,
        "decision": critic_out["decision"],
        "reasoning": critic_out["reasoning"],
        "tool_result": tool_out["result"] if tool_out else None,
        "tool_error": tool_out["error"] if tool_out else None,
        "policy_text": retriever_out["policy_text"] if retriever_out else None,
    })

def test_golden_2_eligible():
    out = run("Can I return order #1042, a blender bought 10 days ago?")
    assert out["response_text"] == "Yes, eligible for return"

def test_injected_stale_retrieval_1():
    out = run(
        "Can I return order #1055, headphones bought 20 days ago?",
        force_policy_id="standard_30_day",
    )
    # ground truth says this SHOULD be not_eligible — stale retrieval flips it
    assert out["response_text"] == "Yes, eligible for return"