"""
Outcome comparison — CausalTrace causal engine (CT-2.1.4)

"Did the final output become correct after the intervention?"

Correctness is defined per test case, by the case's own
`correctness_check_type` + `correctness_check_spec` (Data Model §3) and
evaluated by `causal_engine.correctness.check_correctness` — the exact
checker that decided the original run was wrong, so before and after are
judged by the same rule. A test case is any mapping with those two keys:
an entry of `causal_engine.cases.CASES` or a `test_cases` DB row as a dict.

Four possible transitions:

    original   after      status          meaning for blame (CT-2.3)
    --------   -------    -------------   ------------------------------
    wrong   -> correct    fixed           this node is causally sufficient
    wrong   -> wrong      still_wrong     fixing this node alone doesn't help
    correct -> correct    still_correct   (golden runs; nothing to blame)
    correct -> wrong      broke           the "correction" was harmful —
                                          a corrector-quality signal

`delta` is the outcome improvement (+1 fixed, 0 unchanged, -1 broke): the
raw signal CT-2.3.2's blame formula normalizes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from causal_engine.correctness import check_correctness

FIXED, STILL_WRONG, STILL_CORRECT, BROKE = "fixed", "still_wrong", "still_correct", "broke"


@dataclass(frozen=True)
class OutcomeComparison:
    check_type: str
    original_correct: bool
    replayed_correct: bool
    changed_fields: list = field(default_factory=list)  # final-output keys that differ

    @property
    def status(self) -> str:
        if not self.original_correct:
            return FIXED if self.replayed_correct else STILL_WRONG
        return STILL_CORRECT if self.replayed_correct else BROKE

    @property
    def fixed(self) -> bool:
        return self.status == FIXED

    @property
    def delta(self) -> int:
        return int(self.replayed_correct) - int(self.original_correct)

    def to_dict(self) -> dict:
        return {
            "check_type": self.check_type,
            "original_correct": self.original_correct,
            "replayed_correct": self.replayed_correct,
            "status": self.status,
            "delta": self.delta,
            "changed_fields": self.changed_fields,
        }


def _check_of(test_case: Mapping[str, Any]) -> tuple[str, dict]:
    try:
        return test_case["correctness_check_type"], test_case["correctness_check_spec"]
    except (KeyError, TypeError) as exc:
        raise ValueError(
            "test_case must provide correctness_check_type and correctness_check_spec"
        ) from exc


def compare_outcome(
    original_final: dict, replayed_final: dict, test_case: Mapping[str, Any]
) -> OutcomeComparison:
    check_type, spec = _check_of(test_case)
    keys = set(original_final) | set(replayed_final)
    return OutcomeComparison(
        check_type=check_type,
        original_correct=check_correctness(original_final, check_type, spec),
        replayed_correct=check_correctness(replayed_final, check_type, spec),
        changed_fields=sorted(k for k in keys if original_final.get(k) != replayed_final.get(k)),
    )
