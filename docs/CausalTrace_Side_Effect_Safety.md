# CausalTrace — Side-Effect Safety During Counterfactual Replay

**Tasks:** `CT-2.2.1` (inventory) · `CT-2.2.2` (sandbox) · `CT-2.2.3` (tests) · `CT-2.2.4` (this document)
**Code:** `agents/tool_safety.py`, `causal_engine/sandbox.py`, `agents/tool_caller.py`
**Tests:** `tests/test_side_effect_safety.py`

---

## 1. The guarantee

> **During causal analysis (counterfactual replay, reference correction, and
> LLM correction), CausalTrace never executes a live tool. Every tool call is
> answered by a separate, mock-only sandbox, either from the original run's
> recorded response or from a simulator that validates and shapes the
> response exactly as the live tool would, without performing the action. If
> any code path still reaches a live tool while a sandbox is open, the live
> tool refuses to run and the analysis fails loudly.**

This holds for read-only tools as well as writes. Replay performs no live
I/O at all, which also keeps it deterministic. The original pipeline run is
production and is *not* sandboxed; it may act. Only the analysis of that run
is guaranteed side-effect-free.

Why it matters (scope doc, principle 3): blame scoring replays a failing run
once per node, and more than once with an LLM corrector. Without this
guarantee, debugging a refund failure could issue the refund again on every
replay.

---

## 2. Inventory of side effects (CT-2.2.1)

### 2.1 Tools

Source of truth: `TOOL_REGISTRY` in `agents/tool_safety.py`. In the toy
pipeline both tools are mocks, so each one is classified by what the real
call it stands in for would do ("even mocked ones").

| Tool | Class | Reversible | Real-world action | Toy behaviour | During replay |
|---|---|---|---|---|---|
| `get_order_status(order_id)` | `read_only` | n/a | GET from the order-management API | fixture lookup in `_ORDER_TABLE` | recording, otherwise simulator (fixture read) |
| `issue_refund(order_id, amount)` | **`write`** | **No** | POST a refund to the payment provider; money leaves the company | validates args, **appends to `_REFUND_LEDGER`**, returns a confirmation | recording, otherwise simulator (validate + shape, **no ledger write**) |

`_REFUND_LEDGER` is the toy pipeline's stand-in for the outside world. It
makes "a real side effect happened" observable and testable.

### 2.2 Other effects a replay could have

| Surface | Is it a world-state side effect? | Status |
|---|---|---|
| Customer-facing reply (`executor.response_text`) | Would be in production (sending the message), but the toy pipeline has no delivery step; the executor only returns text | No action exists. **If a send step is added, it must be registered as a `write` tool** (§5) |
| LLM calls (`llm_client` passed to replay or to `LLMCorrector`) | No. Cost and nondeterminism only | Out of scope for CT-2.2. Replay defaults to `llm_client=None`; cost is tracked separately (cost-estimation doc) |
| Postgres writes | Not during replay: the engine persists nothing | CT-2.4.2 will write replay results to their own tables linked to the original run, and must never update the original run's rows |
| Trace pollution (agents self-recording into an enclosing trace) | No, but it would corrupt evidence | Already prevented: every agent call in the engine runs under `outside_any_trace()` |

---

## 3. Mechanism (CT-2.2.2)

The architecture doc (§4, item 5) requires a *different, mock-only
implementation* rather than the production interface with a safe-mode flag.
CT-2.2 implements that requirement, plus an independent runtime backstop.

```
                     production (run_pipeline)               causal analysis (replay, correctors)
                     ─────────────────────────               ───────────────────────────────────
tool_caller logic    call_tool(...)                          call_tool(...)        <- same decision logic
                          │ tools=LIVE_TOOLS                      │ tools=sandbox.as_tools()
                          ▼                                       ▼
tool layer           @live_tool get_order_status          ReplaySandbox.execute(name, args)
                     @live_tool issue_refund ──► ledger      1. recording from the original trace
                                                             2. simulator (shared validation, no action)
                                                             3. otherwise fail closed
```

**Layer 1: structural separation.**
- `causal_engine` has exactly one way to build an agent registry,
  `sandboxed_agent_registry()`, and its `tool_caller` is always bound to a
  `ReplaySandbox`. There is no live variant to choose by mistake.
- No `causal_engine` module imports a live tool, `LIVE_TOOLS` or
  `tool_caller_agent`. `test_causal_engine_never_imports_a_live_tool` checks
  this statically (AST) on every module, so a future import fails CI.
- `ReferenceCorrector` and `LLMCorrector`'s tool grounding use the same
  sandbox, seeded from the trace being corrected.

**Layer 2: runtime tripwire.**
- Every live tool is wrapped with `@live_tool(name)`. While any sandbox
  scope is open (`ReplaySandbox.active()`, entered around every agent call
  and every grounding step), a live tool raises `LiveToolCallBlocked`
  *before its body runs*, and the attempt is logged.
- The check is "is any sandbox open?", a context variable the engine sets.
  It is not a configuration flag, and nothing inside a replay can switch it
  off. A custom agent registry, a test double or a future refactor that
  reaches a live tool gets an exception, not a refund.
- `call_tool` only catches the tools' own errors (`OrderNotFoundError`,
  `ToolArgSchemaError`), so a block cannot be swallowed into a tool `error`
  field.

**Fail-closed on new tools.**
- `@live_tool` refuses an unregistered name at import time, so an
  unclassified tool cannot be defined.
- The sandbox refuses unregistered tools (`UnregisteredToolError`) and
  registered tools with no simulator (`UnsandboxedToolError`).
- `test_every_registered_tool_has_a_simulator` and
  `test_every_tool_the_agent_can_call_is_classified` keep the schema's
  `tool_name` enum, the registry, `LIVE_TOOLS` and `SIMULATORS` in lockstep.

**Replay faithfulness is preserved.** A sandboxed response is identical to
what the live tool would have returned, down to the refund `confirmation_id`
format, because simulators reuse the live tool's pure helpers
(`lookup_order`, `validate_refund_args`, `refund_response`, …) and stop
before the action. Downstream agents therefore see the same world the
original run saw, and a replay still differs from the original in exactly
one place: the intervened node. Provenance is kept out-of-band in
`ReplaySandbox.calls` and exposed as `ReplayedRun.to_dict()["sandbox"]`:

```json
{"calls": [{"tool_name": "issue_refund", "args": {"order_id": "1042", "amount": 49.99},
            "side_effect": "write", "source": "recording", "result": {...}, "error": null,
            "suppressed_side_effect": true}],
 "suppressed_side_effects": 1}
```

Recordings are preferred over simulation because in a real deployment a
write's response (a refund confirmation, a message ID) cannot be recomputed
without performing the write, but the original run already captured it.
Only successful original calls are recorded. Failed calls had no effect and
are re-validated by the simulator. Matching is type-strict (canonical JSON),
so `amount=True` never matches a recording made with `amount=1`.

---

## 4. Evidence (CT-2.2.3)

`tests/test_side_effect_safety.py` (57 tests, offline) uses two independent
detectors:

1. `refunds_issued()`: the refund ledger. Did money move?
2. `live_execution_counts()`: how many times any live tool body actually
   ran, reads included. Did a live call happen at all?

Each replay test snapshots both after the original run and requires both to
be unchanged after the analysis.

| Claim | Test(s) |
|---|---|
| The detectors fire on the production path (so silence means something) | `TestDetectorsWork` |
| Full causal analysis of **every node of every seed case** (9 cases) with the reference and manual correctors executes zero live tools and moves zero money | `test_full_causal_analysis_never_executes_a_live_tool` |
| Refund replays suppress the write and report it (recording for golden-5, simulator for the schema-mismatch case) | `test_refund_replays_suppress_the_write_and_report_it` |
| Fixing the schema-mismatch case flips the outcome to FIXED on a *simulated* refund confirmation | `test_schema_mismatch_fix_simulates_the_refund_it_would_have_issued`, `test_llm_corrector_grounds_a_refund_without_issuing_it` |
| A replay or corrector deliberately wired to live tools is **blocked, not obeyed** | `test_a_registry_wired_to_live_tools_is_blocked_not_obeyed`, `test_a_reference_corrector_wired_to_live_tools_is_blocked`, `test_llm_corrector_cannot_be_pointed_at_a_live_tool` |
| Sandboxed responses equal live responses (all fixture orders, valid and invalid refund args) | `TestSandbox` |
| The inventory cannot drift from the code | `TestInventory` |
| `causal_engine` has no import path to a live tool | `test_causal_engine_never_imports_a_live_tool` |

**Mutation check.** Each safety mechanism was deliberately broken and the
suite was re-run (safety tests together with `test_replay_engine.py`):

| Mutation | Result |
|---|---|
| Replay registry wired to the live `tool_caller_agent` | 44 failures |
| Tripwire disabled | 6 failures |
| Simulator calls the live `issue_refund` | 12 failures |
| Tripwire disabled **and** simulator acts through `LIVE_TOOLS` | 14 failures |

Manual check: `scripts/replay_single_node.py` now prints a sandbox section
with every tool call, its source, and whether a write was suppressed. It
also prints a **measured** live-call count, and exits with code `3` if that
count is non-zero.

---

## 5. Adding a tool: required checklist

1. Add a `ToolSpec` to `TOOL_REGISTRY` (`agents/tool_safety.py`), classified
   by what the **real** call does. When in doubt, use `write` and
   `reversible=False`.
2. Split the implementation into pure helpers (lookup, validation, response
   shaping) plus the action, and decorate the live function with
   `@live_tool("<name>")`.
3. Add it to `LIVE_TOOLS` and the `tool_name` enum in
   `TOOL_CALLER_OUTPUT_SCHEMA`.
4. Add a simulator to `SIMULATORS` (`causal_engine/sandbox.py`) built from
   the same pure helpers, and a matching entry in `ReplaySandbox.as_tools()`.
5. Extend `TestSandbox` with a live-vs-simulated equality test, and give it
   a detector if it writes.

Steps 1, 3 and 4 are enforced by CI. Skipping step 2 means the tool can be
defined, but the import-time check rejects it if it isn't registered.

---

## 6. Limitations (threat model)

- **In-process guarantee, not a security boundary.** The tripwire stops
  accidental and buggy paths inside the Python process. It does not stop
  deliberately malicious code: anything can bypass a decorator or open its
  own socket. Isolating untrusted agents (network egress rules, separate
  process) is future work for real-pipeline integration, which is out of
  scope for v1.
- **Only registered tools are covered.** An agent that does raw I/O
  (`requests.post(...)`) instead of going through a registered tool is not
  covered. In the toy pipeline every external action goes through
  `tool_caller`. Keeping it that way is a review rule.
- **Simulator fidelity.** A simulator is only as faithful as the shared
  helpers it reuses. Live-vs-simulated equality tests guard the toy tools.
  For a real API, a simulator answering novel args is an approximation, and
  `source: "simulator"` flags it in the replay result so blame built on it
  can be weighed accordingly.
- **Recordings reflect the original run's world.** By design, a replay sees
  the world as it was during the original run, not as it is now.

---

## 7. Paper-ready summary

> Counterfactual replay re-executes a failing multi-agent run many times, so
> it must never repeat the run's external actions. CausalTrace enforces this
> with two independent layers. Structurally, the replay engine is wired to a
> separate, mock-only tool backend. It has no import path to production tool
> implementations, and that property is checked statically. The backend
> answers each call from the original run's recorded response when the call
> is identical, and otherwise from a simulator that reuses the production
> tool's validation and response logic but omits the action. At runtime,
> every production tool is guarded by a tripwire that refuses to execute
> while any replay is in progress, so a misconfiguration fails loudly rather
> than acting. Because sandboxed responses are identical to live ones,
> safety does not compromise the single-variable property of the
> counterfactual. Across all nodes of all nine seed scenarios, replay
> executed zero production tool calls, and deliberately disabling either
> layer caused the safety test suite to fail.
