"""
Outcome correctness checks — CausalTrace (CT-1.5.2 finding F2, groundwork for CT-2.1.4)

Moves the three checkers that previously lived only inside tests/ into an
importable module so the Phase 2 causal engine can decide "did the final
output become correct?" without importing test code.

Specs are plain JSON-serializable dicts (Data Model §3: "structured data,
never an inline eval string"), so they can be stored in
`TestCase.correctness_check_spec` as-is. Because JSON can't hold Python
types, `schema_valid` names types as strings:
    "string" | "number" | "integer" | "boolean" | "object" | "array"
("number" accepts int or float but never bool).
"""
from __future__ import annotations

from typing import Any, Callable, Dict

CHECK_TYPES = ("exact_match", "contains_keyword", "schema_valid")

_TYPE_CHECKS: Dict[str, Callable[[Any], bool]] = {
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
}


def _exact_match(final_output: dict, spec: dict) -> bool:
    return final_output.get(spec.get("field", "response_text")) == spec["expected_value"]


def _contains_keyword(final_output: dict, spec: dict) -> bool:
    text = (final_output.get(spec.get("field", "response_text")) or "").lower()
    return all(kw.lower() in text for kw in spec["keywords"])


def _schema_valid(final_output: dict, spec: dict) -> bool:
    obj = final_output.get(spec.get("field", "confirmation"))
    if obj is None:
        return bool(spec.get("allow_none", False))
    if not isinstance(obj, dict):
        return False
    types = spec.get("types", {})
    for key in spec.get("required", []):
        if key not in obj:
            return False
        type_name = types.get(key)
        if type_name is not None and not _TYPE_CHECKS[type_name](obj[key]):
            return False
    return True


_CHECKERS = {
    "exact_match": _exact_match,
    "contains_keyword": _contains_keyword,
    "schema_valid": _schema_valid,
}


def check_correctness(final_output: dict, check_type: str, spec: dict) -> bool:
    """True iff `final_output` (the executor node's output) satisfies the check."""
    if check_type not in _CHECKERS:
        raise ValueError(f"unknown correctness_check_type: {check_type!r}")
    return _CHECKERS[check_type](final_output, spec)
