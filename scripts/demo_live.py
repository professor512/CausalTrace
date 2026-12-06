import sys
import os
import warnings
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "agents"))

from api.config.llm_client import client
from pipeline import run_pipeline
from instrumentation.instrument import Trace, active_trace
from instrumentation.dag import build_dag, node_ids_in_order

INJECTIONS = {
    "1": ("none", {}),
    "2": ("hallucinated tool arg", {"force_order_id": "1099"}),
    "3": ("schema mismatch", {"force_amount": "49.99 dollars"}),
    "4": ("stale retrieval", {"force_policy_id": "standard_30_day"}),
    "5": ("context truncation", {"truncate_fields": ["order_date", "status"]}),
}

print("Sample queries:")
print("  Where's my order #1042?")
print("  Can I return order #1042, a blender bought 10 days ago?")
print("  Can I return order #1055, headphones bought 20 days ago?")
print("  What's your return policy on gift cards?")
print("  Refund order #1042, I already confirmed eligibility.")

while True:
    q = input("\nCustomer query (blank to quit): ").strip()
    if not q:
        break
    print("Inject failure? 1=none 2=hallucinated arg 3=schema mismatch 4=stale retrieval 5=truncation")
    name, kwargs = INJECTIONS.get(input("Choice [1]: ").strip() or "1", INJECTIONS["1"])

    trace = Trace()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        with active_trace(trace):
            run = run_pipeline(q, llm_client=client, **kwargs)

    dag = build_dag(trace)
    print(f"\n--- Trace {trace.run_id[:8]} | injection: {name} ---")
    chain = " -> ".join(dag.nodes[n]["agent_role"] for n in node_ids_in_order(dag))
    print("DAG:", chain)
    for c in trace.calls:
        print(f"\n[{c.sequence_index}] {c.agent_role}  model={c.model_used}  tokens={c.token_usage}")
        print("    output:", {k: v for k, v in c.output.items() if k != "raw_query"})
    print("\nFINAL RESPONSE:", run.final_output["response_text"])
    if w:
        print(f"({len(w)} LLM fallback warning(s): {w[0].message})")