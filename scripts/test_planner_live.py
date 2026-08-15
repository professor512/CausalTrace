import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.config.llm_client import client
from agents.planner import planner_agent

queries = [
    "Where's my order #1042?",
    "Can I return order #1042, a blender bought 10 days ago?",
    "Can I return order #1055, headphones bought 20 days ago?",
    "What's your return policy on gift cards?",
    "Refund order #1042, I already confirmed eligibility.",
]

for q in queries:
    result = planner_agent({"query": q}, llm_client=client)
    print(f"\nQuery: {q}")
    print(f"  -> {result}")