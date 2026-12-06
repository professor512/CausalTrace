# CausalTrace — Toy Pipeline Test Cases

**Task:** `CT-0.4.4` (toy pipeline design decision) — **Finalized.**
**Status:** Domain (§1) and test cases (§2–§3) below are the team's decided design. Actual *code* for the pipeline agents and test fixtures (`CT-1.1.1`–`CT-1.1.11`) is still Phase 1 implementation work and remains `Not Started` — this doc is the design these tasks implement, not the code itself.
**Feeds:** `CT-0.4.3` open item #1 (now resolved against this doc), `CT-1.1.1`–`CT-1.1.11` (pipeline + case implementation), `CT-2.3.4` (blame-score validation), `CT-4.2.3` (later expansion to 50–100+ runs)

---

## 1. Toy Pipeline Domain (Decided)

**Domain:** e-commerce customer support — order status and refund-eligibility queries.

**Why this domain:** it exercises all 5 agent roles naturally without needing live/external data (scope doc §3.1 requires a fixed corpus and mock tools, not real integrations):

- `planner` — decides whether the query needs order lookup, refund-policy lookup, or both.
- `retriever` — looks up refund/return policy text from a small fixed corpus (3–4 short policy docs).
- `tool_caller` — calls one of two mock tools:
  - `get_order_status(order_id)` → returns order status, order date, item(s)
  - `issue_refund(order_id, amount)` → returns a mock confirmation (never a real transaction)
- `critic` — checks the tool-caller's proposed action against the retrieved policy (e.g. "is this order within the return window?") before it's finalized.
- `executor` — produces the final customer-facing response.

**Fixed corpus (retriever's source data):** 3 short policy snippets — standard 30-day return window, exceptions for electronics (14-day window), and non-returnable items (gift cards). Store as static fixtures, not live data.

**Mock order data (tool-caller's source data):** a small fixed table of 5–6 orders with `order_id`, `item`, `order_date`, `status`, covering both in-window and out-of-window cases relative to "today" in the fixture.

---

## 2. Golden Test Cases (`CT-1.1.7`)

Each maps to a `correctness_check_type` from `CausalTrace_Data_Model.md` §3.

| ID | Query | Expected flow | `correctness_check_type` | `correctness_check_spec` (summary) |
|---|---|---|---|---|
| `golden-1` | "Where's my order #1042?" | planner → retriever (skip, not policy-related) → tool_caller (`get_order_status`) → critic (pass-through) → executor | `contains_keyword` | final output must contain the order's actual status and order_id from the fixture |
| `golden-2` | "Can I return order #1042, a blender bought 10 days ago?" | planner → retriever (standard 30-day policy) → tool_caller (`get_order_status`) → critic (10 < 30, eligible) → executor | `exact_match` | expected_output: "Yes, eligible for return" (fixture-defined) |
| `golden-3` | "Can I return order #1055, headphones bought 20 days ago?" | planner → retriever (electronics 14-day exception) → tool_caller → critic (20 > 14, **not** eligible) → executor | `exact_match` | expected_output: "No, outside the return window" |
| `golden-4` | "What's your return policy on gift cards?" | planner → retriever only (no order, no tool call needed) → critic (pass-through) → executor | `contains_keyword` | output must state gift cards are non-returnable |
| `golden-5` | "Refund order #1042, I already confirmed eligibility." | planner → tool_caller (`issue_refund`) → critic (checks refund amount matches order total) → executor | `schema_valid` | output must be a well-formed confirmation object matching the mock refund response schema |

These cover: tool-only flow (`golden-1`), retrieval+tool combined with each of the two policy branches (`golden-2`, `golden-3`), retrieval-only with no tool call (`golden-4`), and the second mock tool (`golden-5`) — so both tools and both retriever branches get golden coverage before any failure is injected.

---

## 3. Injected Failure Scenarios (`CT-1.1.8`–`CT-1.1.11`)

Each is a deliberate corruption of one node's behavior in an otherwise-golden run, so the ground-truth blamed node is known in advance (feeds `TestCase.ground_truth_blamed_node_role` in the data model, and `CT-2.3.4`'s validation).

### `CT-1.1.8` — Hallucinated tool argument

**ID:** `injected-hallucinated-tool-arg-1`
**Base case:** `golden-1` (order status lookup)
**Corruption:** `tool_caller` calls `get_order_status` with an `order_id` that doesn't match the one the customer gave — planner correctly extracted `#1042`, but the tool-caller invents `#1099` instead.
**Ground truth blamed node:** `tool_caller`
**Failure type:** `hallucinated_tool_arg`
**Correctness check:** `exact_match` — final output must reference order `#1042`; since the tool call used the wrong ID, the check fails.

### `CT-1.1.9` — Schema mismatch

**ID:** `injected-schema-mismatch-1`
**Base case:** `golden-5` (refund)
**Corruption:** `tool_caller` calls `issue_refund` with `amount` as a string (`"49.99 dollars"`) instead of the numeric type the mock tool's schema expects, causing a malformed/rejected call that the pipeline doesn't catch.
**Ground truth blamed node:** `tool_caller`
**Failure type:** `schema_mismatch`
**Correctness check:** `schema_valid` — validates the tool-call args against `get_order_status`'s/`issue_refund`'s expected input schema (captured as `Node.expected_output_schema` per the data model), fails on the string-typed amount.

### `CT-1.1.10` — Stale retrieval

**ID:** `injected-stale-retrieval-1`
**Base case:** `golden-3` (electronics, 20-day-old headphones — should be ineligible under the 14-day rule)
**Corruption:** `retriever` returns the **standard 30-day policy** instead of the electronics 14-day exception (i.e. retrieves the wrong/outdated fixture doc), so downstream `critic` wrongly approves the return.
**Ground truth blamed node:** `retriever`
**Failure type:** `stale_retrieval`
**Correctness check:** `exact_match` — expected_output is "No, outside the return window"; the corrupted run produces "Yes, eligible," which fails the check.

### `CT-1.1.11` — Context truncation

**ID:** `injected-context-truncation-1`
**Base case:** `golden-2` (blender, 10 days, eligible)
**Corruption:** `critic`'s input is truncated so it never receives the `order_date` field from the tool-caller's output (only `order_id` and `item` survive truncation) — critic can't evaluate the return window and defaults to an incorrect approval/denial rather than the correct eligibility.
**Ground truth blamed node:** `critic`
**Failure type:** `context_truncation`
**Correctness check:** `exact_match` — expected_output is "Yes, eligible for return"; the truncated run either denies incorrectly or approves without basis, both of which fail the check (the check confirms *correctness of outcome*, while the classifier — not this check — is what later confirms *why*, via `predicted_failure_type`).

---

## 4. Coverage Summary

| Failure type (taxonomy) | Scenario | Blamed node |
|---|---|---|
| `hallucinated_tool_arg` | `CT-1.1.8` | `tool_caller` |
| `schema_mismatch` | `CT-1.1.9` | `tool_caller` |
| `stale_retrieval` | `CT-1.1.10` | `retriever` |
| `context_truncation` | `CT-1.1.11` | `critic` |
| `other` | *(not represented by design — reserved for unanticipated failures found during Phase 4 dataset expansion, `CT-4.2.3`)* | — |

Note `planner` and `executor` have no dedicated failure scenario in this seed set — both are exercised as golden-path nodes across all 5 golden cases, but a failure originating there isn't covered until the dataset expands in Phase 4. Worth a team decision on whether to add a 5th/6th scenario now or accept the gap until `CT-4.2.3`.

---

## 5. Closes `CT-0.4.3` Open Item #1

Mapping back to `CausalTrace_Data_Model.md` §12: all 9 cases above land on one of the three existing `correctness_check_type` values (`exact_match`, `contains_keyword`, `schema_valid`) — **none required `custom_fn`.** The enum as defined is sufficient; no schema change needed before `CT-1.3.2`.

---

## 6. Open Items

- [x] ~~Team sign-off on the proposed domain (§1)~~ **Resolved.** Domain finalized as of this doc closing `CT-0.4.4`.
- [ ] Decide whether `planner`/`executor` need a dedicated failure scenario in the seed set or can wait for Phase 4 (§4). *(Not a blocker for `CT-0.4.4`/`CT-0.4.3` closure — genuinely a Phase 4 dataset-expansion question.)* **Partly addressed by `CT-3.1.2`:** new hooks `planner.force_query_type`, `executor.force_decision` and `executor.drop_context_fields` give planner and executor failures (labels `other` / `context_truncation`) in the classifier's synthetic dataset (`CausalTrace_Failure_Classifier.md` §3). The 9 seed cases are unchanged; promoting one of these to a seed case is still open.
- [ ] Fixture data (order table, policy snippets, mock tool schemas) needs to actually be written as code/data files once `CT-1.1.1`–`CT-1.1.5` begin — this doc defines behavior, not the literal fixture files.
