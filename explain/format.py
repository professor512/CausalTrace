"""Plain-text rendering of an explanation with its citations (CLI, eval sheet)."""
from __future__ import annotations

from typing import Mapping


def _value(v) -> str:
    if isinstance(v, float):
        return f"{v:.4g}"
    return str(v)


def format_explanation(exp: Mapping, *, show_facts: bool = True) -> str:
    """`exp`: Explanation.to_dict() or a stored explanation row."""
    g = exp.get("guardrail") or {}
    head = f"Explanation ({exp.get('generator')}"
    if exp.get("model_used"):
        head += f", {exp['model_used']}"
    head += f", {exp.get('prompt_version')})"
    lines = [head, "", exp.get("text", ""), "", "Citations:"]
    facts = exp.get("facts") or {}
    for i, c in enumerate(exp.get("claims") or [], 1):
        lines.append(f"  {i}. {c['text']}")
        for f in c["fields"]:
            shown = f" = {_value(facts[f])}" if show_facts and f in facts else ""
            lines.append(f"       - {f}{shown}")
    status = "passed" if g.get("passed") else "FAILED"
    lines += ["", f"Guardrails: {status} (LLM attempts: {g.get('attempts', 0)})"]
    if g.get("fallback_reason"):
        lines.append(f"  fell back to the template: {g['fallback_reason']}")
    for v in g.get("violations") or []:
        lines.append(f"  rejected: {v}")
    return "\n".join(lines)


__all__ = ["format_explanation"]
