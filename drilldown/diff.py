"""Leaf-by-leaf diff of two agent outputs (CT-4.1.2)."""
from __future__ import annotations

from typing import Any, Mapping

_MISSING = object()


def json_type(value: Any) -> str:
    if value is None or value is _MISSING:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def diff_outputs(actual: Any, corrected: Any, prefix: str = "") -> list[dict]:
    """Every leaf that differs, in key order. Objects are walked; arrays and
    scalars are compared as whole values.

    Each entry: {path, kind, actual, corrected} where kind is
      changed  same JSON type, different value
      type     both present and non-null, different JSON types ("49.99 dollars" -> 49.99)
      added    missing or null in actual, present in corrected
      removed  present in actual, missing or null in corrected
    """
    if isinstance(actual, Mapping) and isinstance(corrected, Mapping):
        out: list[dict] = []
        for key in sorted(set(actual) | set(corrected), key=str):
            path = f"{prefix}.{key}" if prefix else str(key)
            out += diff_outputs(actual.get(key, _MISSING), corrected.get(key, _MISSING), path)
        return out
    if actual == corrected and json_type(actual) == json_type(corrected):
        return []
    ta, tc = json_type(actual), json_type(corrected)
    if ta == "null" and tc != "null":
        kind = "added"
    elif tc == "null" and ta != "null":
        kind = "removed"
    elif ta != tc:
        kind = "type"
    else:
        kind = "changed"
    return [{
        "path": prefix,
        "kind": kind,
        "actual": None if actual is _MISSING else actual,
        "corrected": None if corrected is _MISSING else corrected,
    }]


def summarize(changes: list[dict], limit: int = 3) -> str:
    """'decision: eligible -> not_eligible; policy_id: a -> b; +2 more'."""
    def show(v: Any) -> str:
        if isinstance(v, str):
            return v if len(v) <= 40 else v[:37] + "..."
        if v is None:
            return "null"
        text = str(v).lower() if isinstance(v, bool) else str(v)
        return text if len(text) <= 40 else text[:37] + "..."

    parts = [f"{c['path']}: {show(c['actual'])} -> {show(c['corrected'])}" for c in changes[:limit]]
    if len(changes) > limit:
        parts.append(f"+{len(changes) - limit} more")
    return "; ".join(parts)
