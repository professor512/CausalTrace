"""
Failure-type taxonomy — CausalTrace (CT-3.1.1)

The five labels are fixed by the scope doc (§3.4) and the data model (§7);
the database enforces the same set in CHECK constraints on
`test_cases.failure_type`, `runs.injected_failure_type` and
`classification_results.predicted_failure_type`. This module is the single
place that says what each label *means*, so that the people (and the
generator in `classifier.scenarios`) who label data apply the same rule.

What is being classified
------------------------
A failure type is a property of a *blamed node*: the causal engine has
already shown, by counterfactual replay, that correcting this node fixes
the run (or is necessary for the joint fix). The classifier only answers
"what went wrong at this node". Nodes with zero blame get no failure type.

Labelling rule
--------------
Apply the checks in `PRECEDENCE` order and take the first that matches.
Order matters only for genuinely ambiguous cases, e.g. a refund amount of
"49.99 dollars" is both badly typed and arguably invented; it is labelled
`schema_mismatch` because the type violation is the more specific,
mechanically checkable defect.

    1. stale_retrieval        the node retrieves context, and returned a
                              valid document that is the wrong or outdated
                              one for this query
    2. schema_mismatch        a value the node produced violates the type or
                              format contract of its consumer (tool argument
                              schema, output schema)
    3. hallucinated_tool_arg  a tool argument is well typed but not grounded
                              in the node's input (an invented id or amount)
    4. context_truncation     the node's own logic was right, but information
                              it needed existed upstream and did not reach it
                              (dropped or cut from its input / context)
    5. other                  any failure none of the above describes:
                              misrouting/planning errors, rendering or
                              decision-handling errors, wrong tool choice

`other` is a real class, not a dumping ground for "could not decide": a
labeller who cannot decide between two named types applies the precedence.
"""
from __future__ import annotations

from dataclasses import dataclass

HALLUCINATED_TOOL_ARG = "hallucinated_tool_arg"
SCHEMA_MISMATCH = "schema_mismatch"
STALE_RETRIEVAL = "stale_retrieval"
CONTEXT_TRUNCATION = "context_truncation"
OTHER = "other"

# Same order as api/db/models.py FAILURE_TYPES and the SQL CHECK constraints.
FAILURE_TYPES = (
    HALLUCINATED_TOOL_ARG,
    SCHEMA_MISMATCH,
    STALE_RETRIEVAL,
    CONTEXT_TRUNCATION,
    OTHER,
)

# The order in which labelling checks are applied (see module docstring).
PRECEDENCE = (
    STALE_RETRIEVAL,
    SCHEMA_MISMATCH,
    HALLUCINATED_TOOL_ARG,
    CONTEXT_TRUNCATION,
    OTHER,
)


@dataclass(frozen=True)
class FailureTypeDef:
    name: str
    title: str
    definition: str        # the labelling rule
    signature: str         # what it looks like in causal-engine output
    typical_roles: tuple   # where it occurs in the toy pipeline
    seed_case: str | None  # the Phase 1 scenario that introduced it
    not_to_confuse: str    # the nearest neighbouring label and how to tell them apart


TAXONOMY: dict[str, FailureTypeDef] = {
    HALLUCINATED_TOOL_ARG: FailureTypeDef(
        name=HALLUCINATED_TOOL_ARG,
        title="Hallucinated tool argument",
        definition=(
            "A tool was called with an argument that is well typed but not grounded in the "
            "node's input: an order id the customer never gave, an amount that is not the "
            "order total."
        ),
        signature=(
            "Correction changes a tool argument's value but not its type; the corrected value "
            "appears in the node's input and the actual one does not; the tool may fail with "
            "'not found' or succeed on the wrong record."
        ),
        typical_roles=("tool_caller",),
        seed_case="injected-hallucinated-tool-arg-1",
        not_to_confuse=(
            "schema_mismatch: if the argument also has the wrong type or format, it is a "
            "schema mismatch (precedence 2 before 3)."
        ),
    ),
    SCHEMA_MISMATCH: FailureTypeDef(
        name=SCHEMA_MISMATCH,
        title="Schema mismatch",
        definition=(
            "A value the node produced violates the type or format its consumer expects: a "
            "string or boolean where a tool requires a number, a malformed field."
        ),
        signature=(
            "Correction changes a value's JSON type (string -> number); the tool rejects the "
            "call with a type/argument error; downstream structured output (e.g. a refund "
            "confirmation) is missing."
        ),
        typical_roles=("tool_caller",),
        seed_case="injected-schema-mismatch-1",
        not_to_confuse=(
            "hallucinated_tool_arg: a correctly typed but wrong value is hallucinated, not a "
            "schema mismatch."
        ),
    ),
    STALE_RETRIEVAL: FailureTypeDef(
        name=STALE_RETRIEVAL,
        title="Stale or wrong retrieval",
        definition=(
            "A retrieval node returned a valid document that is the wrong or outdated one for "
            "the query (e.g. the general 30-day policy instead of the electronics 14-day "
            "exception)."
        ),
        signature=(
            "Correction swaps the retrieved document id/text; the actual document matches the "
            "query worse than the corrected one; downstream decisions flip with the policy."
        ),
        typical_roles=("retriever",),
        seed_case="injected-stale-retrieval-1",
        not_to_confuse=(
            "context_truncation: if the right document was retrieved but did not reach a later "
            "agent, the later agent's failure is truncation."
        ),
    ),
    CONTEXT_TRUNCATION: FailureTypeDef(
        name=CONTEXT_TRUNCATION,
        title="Context truncation",
        definition=(
            "The node's own logic was right, but information it needed existed upstream and did "
            "not reach it: fields cut from its input or context window."
        ),
        signature=(
            "Correction restores output fields that depend on missing context (e.g. "
            "days_since_order), clears fallback flags, or replaces a 'no information' response; "
            "the node's routing/decision logic is otherwise unchanged."
        ),
        typical_roles=("critic", "executor"),
        seed_case="injected-context-truncation-1",
        not_to_confuse=(
            "other: if the node had the information and still produced the wrong decision or "
            "rendering, it is not truncation."
        ),
    ),
    OTHER: FailureTypeDef(
        name=OTHER,
        title="Other",
        definition=(
            "A failure none of the four named types describes, such as a planner misrouting the "
            "query (wrong query type) or an executor rendering a decision other than the one it "
            "was given."
        ),
        signature=(
            "Varies. In the toy pipeline: corrections that change the query type and the stages "
            "that run (planner), or the executor's decision field without any missing context."
        ),
        typical_roles=("planner", "executor"),
        seed_case=None,
        not_to_confuse="Apply the precedence first; 'other' is the last rule, not 'unsure'.",
    ),
}


def is_failure_type(value) -> bool:
    return value in FAILURE_TYPES


def validate_failure_type(value: str) -> str:
    """Return `value` if it is in the taxonomy, else raise ValueError."""
    if value not in FAILURE_TYPES:
        raise ValueError(f"unknown failure type {value!r}; expected one of {FAILURE_TYPES}")
    return value


def describe(name: str) -> FailureTypeDef:
    return TAXONOMY[validate_failure_type(name)]


__all__ = [
    "CONTEXT_TRUNCATION", "FAILURE_TYPES", "HALLUCINATED_TOOL_ARG", "OTHER", "PRECEDENCE",
    "SCHEMA_MISMATCH", "STALE_RETRIEVAL", "TAXONOMY", "FailureTypeDef", "describe",
    "is_failure_type", "validate_failure_type",
]
