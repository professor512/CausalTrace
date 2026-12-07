"""
Agent drill-down — CausalTrace (CT-4.1, Screen 3)

Everything Screen 3 shows about one agent of one run, computed from what is
already stored: the agent's recorded input and output (the trace), and, once
the run has been replayed, the corrector's corrected output, the blame
evidence and the counterfactual downstream outputs (the replay batch).

    build_drilldown(trace, run, batch, role) -> dict     drilldown.view

Parts (pure functions, no I/O, no LLM):

    diff.py         actual vs corrected output, leaf by leaf (4.1.2)
    evidence.py     per-role metadata (4.1.3), the "why was the wrong output
                    picked" mechanism (4.1.4) and the suggested fix (4.1.6),
                    each built only from recorded values
    propagation.py  how the corrected output travels downstream in the
                    counterfactual run, agent by agent, to the final answer (4.1.5)
    view.py         assembles the response of GET /runs/{id}/agents/{role}

Rule: every statement names the recorded values it rests on (`evidence`),
the same discipline as the explanation generator (CT-3.2). Fault-injection
hooks (`force_*`, `truncate_fields`, ...) are reported as what they are,
test-harness settings, never as the agent's own reasoning.
"""
from drilldown.view import build_drilldown

__all__ = ["build_drilldown"]
