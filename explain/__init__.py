"""
Explanation generator — CausalTrace Layer 4 (CT-3.2).

Turns a replay batch's causal-test result into a short plain-language
root-cause explanation, without inventing anything the test didn't establish:

    facts.py       the ONLY input: a whitelisted fact sheet built from the
                   stored blame report (CT-3.2.1)
    prompt.py      the prompt template over that fact sheet (CT-3.2.1)
    guardrails.py  every sentence must cite fact ids, and its numbers, agents,
                   failure types and causal claims must match them (CT-3.2.3)
    generator.py   the LLM generator with retries and a deterministic
                   template fallback (CT-3.2.2)
"""
