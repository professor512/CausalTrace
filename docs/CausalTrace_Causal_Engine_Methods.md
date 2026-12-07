# CausalTrace — Causal Engine: Design and Validation (Phase 2)

**Task:** `CT-2.5.2`. This is an internal write-up of the causal engine as
built in CT-2.1 to CT-2.4, with its validation results. It is structured as
the skeleton of the paper's **Methods** and **Evaluation** sections.
Component docs hold the detail: `CausalTrace_Side_Effect_Safety.md`,
`CausalTrace_Blame_Scoring.md`, `CausalTrace_Replay_CLI_and_API.md`.

---

## 1. Problem

A multi-agent pipeline produces a wrong final answer. Logs show what each
agent did, but not **which agent caused the failure**. CausalTrace answers
that by intervention rather than inspection: it changes one agent's output
to a corrected one, re-runs everything downstream, and observes whether the
answer becomes correct.

**Setting (v1).** A fixed sequential pipeline of five roles, *planner →
retriever → tool_caller → critic → executor*. Stages are gated by the
planner: the retriever runs only when a policy lookup is needed, and the
tool caller only when an order lookup is needed. All agents have a
deterministic path, and four of them have an optional LLM path.

## 2. Formulation

- **A run** is a trace τ = (x₁ … x_k) of recorded nodes. Each node *i* has
  a role, an input *uᵢ*, an output *xᵢ* and an output schema *Sᵢ*. Inputs
  are a deterministic function of upstream outputs: *uᵢ = bᵢ(x₁ … x_{i−1})*,
  the same input builders the orchestrator uses (`agents/stage_inputs.py`).
- **Correctness** is a per-test-case predicate *C(y)* on the final output
  *y*. It is structured data (exact match, keyword containment or schema
  validity), never code, and it decides both the original run and every
  replay.
- **Failure:** *C(y) = false*.
- **Intervention** do(xᵢ := x̃ᵢ) replaces node *i*'s output with a
  schema-valid corrected output x̃ᵢ. Upstream nodes are kept, and downstream
  nodes are re-executed on re-derived inputs, giving a counterfactual answer
  ỹ⁽ⁱ⁾.
- **Attribution goal:** a score *βᵢ* per node, with βᵢ high exactly when
  correcting node *i* is what makes the answer correct.

## 3. Intervention: correctors (CT-2.1.1–2.1.2)

A corrector maps a recorded node to an `Intervention` (a corrected output
plus provenance). Every corrected output is validated against *Sᵢ* before
use; an invalid one raises an error and is never replayed.

| Corrector | How x̃ᵢ is produced | Role in the study |
|---|---|---|
| **Reference** | Re-runs the node's own agent on *uᵢ* with the fault-injection hooks removed | **Oracle** upper bound: it exists only because faults are injected. Validates the scoring, not the method |
| **LLM** | Schema-constrained JSON from `gemini-3.5-flash-lite`, given the role specification, *uᵢ*, *xᵢ* and *Sᵢ* | **The method** |
| Manual | Supplied by a person (dashboard "replay with fix") | Tooling |

**What the LLM corrector is and isn't given.** It is told the final answer
was judged wrong, but it is never shown the expected answer or the
correctness check (otherwise every intervention would trivially succeed),
nor the fault-injection hooks.

**Grounding.** Fields the LLM must not invent are overwritten after
generation:
- `raw_query` is pinned to the node's input;
- retriever `policy_text` and `category` come from the corpus entry for the
  chosen `policy_id`;
- tool-caller `result` and `error` come from executing the chosen call in
  the sandbox (§5).

**Retries and rate limits.** A parse or schema failure is fed back to the
model and retried, up to 3 attempts. Provider rate limits (HTTP 429) are
waited out using the server's retry hint and are not counted as attempts.

**Prompt v2 (CT-4.4.1, `PROMPT_VERSION = "corrector-v2"`).** The held-out
evaluation (CT-4.3, Evaluation Results §5) found two systematic problems
with v1, and v2 adds a rule for each:

- **Read-only data access.** An agent can read state that isn't in its
  recorded input *uᵢ*: the tool caller reads the order record, and the
  refund amount is its `order_total`. From *uᵢ* alone the corrector can
  only guess such a value; this caused every v1 miss. The corrector now
  repeats the agent's read, read-only, for the id in *uᵢ* (never one taken
  from the faulty output) and shows it in the prompt. It reveals nothing
  about the fault: the read is the one a correct agent would make.
- **No compensation.** The corrector must use only facts in *uᵢ*, plus that
  read. A corrected critic applies the policy category it was given, even
  when the item suggests another, and a corrected executor doesn't answer
  the query itself. Otherwise a downstream correction can "fix" the answer
  despite a faulty input and wrongly share the blame (§8.2).

## 4. Counterfactual replay (CT-2.1.3–2.1.4)

`replay_from(τ, do(xᵢ := x̃ᵢ))` builds a new trace:

- nodes before *i* are reused verbatim;
- node *i* takes the value x̃ᵢ;
- each later node is re-executed, with *uⱼ* rebuilt by the same builders as
  the original run.

**Faithfulness rules**, which make a replay differ from the original in
exactly one variable:
1. **Same input builders and stage gating as production.** A corrected
   planner can enable or skip a downstream stage.
2. **Every other node's injected fault is preserved.** Only the intervened
   node is fixed, so blame cannot leak upstream when a downstream fault is
   silently removed.
3. **The identity intervention reproduces the original run exactly.** This
   is verified for every node of every case (`test_identity_intervention_reproduces_original_run`).

**Outcome:** the original and counterfactual answers are compared with the
same *C*, giving one of four transitions: `fixed` (wrong → right),
`still_wrong`, `still_correct` or `broke` (right → wrong).

## 5. Side-effect safety (CT-2.2)

Replay re-executes a run many times, so it must never repeat the run's
external actions (here, `issue_refund`). There are two independent layers:

1. **Structural.** The engine is wired to a separate, mock-only tool
   backend that has no import path to production tools, and this is checked
   statically. A call is answered from the original run's recorded response
   when it is identical, and otherwise by a simulator that reuses the live
   tool's validation and response logic but omits the action. Unregistered
   tools fail closed.
2. **Runtime tripwire.** Production tools refuse to execute while any
   replay is in progress, so a misconfigured registry fails loudly instead
   of acting.

Sandboxed responses are byte-identical to live ones, so safety doesn't
break faithfulness.

**Evidence:**
- zero live tool executions across all nodes of all cases;
- disabling either layer makes the safety suite fail (mutation check: 6–44
  failures depending on the layer).

## 6. Blame scoring (CT-2.3)

**Per-node evidence.** Each node is intervened on *T* times (*T* = 1 for
deterministic correctors, 3–5 for the LLM). If x̃ᵢ = xᵢ, the replay is
skipped because the outcome is unchanged by definition.

**Score.** Let *nᵢ* be the number of valid trials for node *i*:

```
sufficiency_i = (# trials where the answer became correct) / n_i   ∈ [0, 1]
β_i           = sufficiency_i / Σ_j sufficiency_j
```

- **sufficiency_i** is an empirical *probability of sufficiency* for node
  *i*, conditioned on the observed failure and taken over the corrector's
  intervention distribution.
- **βᵢ** normalises these into shares (the dashboard's "Retriever 82%").
  Raw sufficiency is reported alongside, because normalising hides absolute
  strength.

**Verdicts and edge cases:**

| Condition | Verdict | β |
|---|---|---|
| *C(y)* = true | `not_failed` | 0 for every node (no false positives by construction; harmful corrections are reported as `breaks`) |
| Σ sufficiency > 0 | `root_cause` | As above. **Ties go to the most upstream node**: if fixing upstream suffices, a downstream "fix" is compensation |
| No single node fixes it, joint repair does | `joint_cause` | Split equally across the necessary nodes |
| Nothing fixes it | `unattributed` | 0 |
| Nothing fixes it, and some corrections failed | `inconclusive` | 0 |

**Joint fallback** for masked multi-node faults. Two faults can hide each
other: given a wrong upstream policy, a truncated critic gives the same
answer as a healthy one, so its correction is the identity. The fallback:

```
walk(skip):  τ' ← τ
             for node i in pipeline order (stop once C(answer(τ')) holds):
                 if i = skip: continue
                 x̃ ← correct(node i of τ')            # in the already-repaired world
                 if x̃ ≠ xᵢ:  τ' ← replay(τ', do(xᵢ := x̃));  R ← R ∪ {i}
             return R, C(answer(τ'))
R, fixed  ← walk(none)
necessary ← { i ∈ R : not walk(skip = i).fixed }
β_i = 1/|necessary| for i ∈ necessary   (or 1/|R| over R if none is individually necessary)
```

This costs at most |R| + 1 walks with |R| ≤ 5, and the fallback runs only
when no single intervention suffices.

## 7. System interfaces (CT-2.4)

- **Shared replay service.** `replay_run(session, run_id, corrector, trials)`
  loads a stored trace, resolves *C* from the run's test case, scores blame
  and persists a **replay batch**. The batch is one `replay_batches` row
  (verdict, root causes, corrector, full report) plus one `replay_results`
  row per tested node (corrected output, outcome, βᵢ).
- **Entry points:** the CLI (`scripts/replay_run.py`) and
  `POST /runs/{id}/replay`, plus `GET /runs/{id}/replays[/{batch}]`.

## 8. Validation (CT-2.3.4, CT-2.5.1)

**Cases.**
- 5 golden runs.
- 4 single-fault injected runs, each with a hand-labelled culprit:
  hallucinated tool argument and schema mismatch (tool_caller), stale
  retrieval (retriever), context truncation (critic).
- 1 two-fault run (retriever + critic, masking each other).

**Protocol.** For each case: run the pipeline → store the run → replay →
read the stored blame back → check it.

**Metrics:**
- top-1 attribution accuracy on injected cases;
- mean β on the ground-truth node;
- false positives on golden runs;
- joint-attribution correctness;
- cost (corrections, downstream replays, tokens).

### 8.1 Reference corrector (oracle): validates the scoring

`python scripts/phase2_validation.py --offline --include-multi` (the full
table is in `docs/results/phase2_validation_reference_offline.md`; the
`--db` and `--api` modes run the same checks through Postgres and the HTTP
API):

| Case | Verdict | Planner | Retriever | Tool caller | Critic | Executor | Result |
|---|---|---|---|---|---|---|---|
| golden-1 … 5 | not_failed | 0 | 0 | 0 | 0 | 0 | PASS ×5 |
| hallucinated-tool-arg | root_cause | 0 | – | **100** | 0 | 0 | PASS |
| schema-mismatch | root_cause | 0 | – | **100** | 0 | 0 | PASS |
| stale-retrieval | root_cause | 0 | **100** | 0 | 0 | 0 | PASS |
| context-truncation | root_cause | 0 | 0 | 0 | **100** | 0 | PASS |
| multi-fault | joint_cause | 0 | **50** | 0 | **50** | 0 | PASS |

- **Top-1 accuracy:** 4/4.
- **Mean β on the true node:** 100%.
- **False positives:** 0/5.
- **Joint attribution:** 1/1.

**Through Postgres and the HTTP API:**
- The CT-2.4 suites ran against a local Postgres 16 with 37 passed and 0
  skipped. `POST /runs/{id}/replay` on the context-truncation case gave
  critic 100%.
- The full ten-case sweep through the database and the API is
  `tests/test_phase2_wrapup_db.py` and
  `phase2_validation.py --db` / `--api`. Record its result here once it has
  been run.

### 8.2 LLM corrector: the method

Measured on 2026-12-06 with `gemini-3.5-flash-lite`, `--trials 1`, on the
injected cases. This is the first run without rate limiting (`--rpm 14`):

| Case | Planner | Retriever | Tool caller | Critic | Executor | Primary = truth? |
|---|---|---|---|---|---|---|
| hallucinated-tool-arg | 0 | – | **100** | 0 | 0 | yes |
| schema-mismatch | 0 | – | **100** | 0 | 0 | yes |
| stale-retrieval | 0 | **50** | 0 | 50 | 0 | yes (tie → upstream) |
| context-truncation | 0 | 0 | 0 | **50** | 50 | yes (tie → upstream) |
| multi-fault | 0 | 0 | 0 | 100 | 0 | **no** (expected retriever + critic, joint) |

- **Top-1 accuracy:** 4/4 single-fault cases.
- **Mean β on the true node:** 75%.
- **Multi-fault:** 0/1.
- **Variance:** in an earlier, partly rate-limited run, context-truncation
  came out critic 100 / executor 0, so with *T* = 1 the scores vary between
  runs. Use *T* ≥ 3 for reported numbers.

**Finding: compensation.** The LLM's corrections of downstream agents
"fix" upstream errors despite the instruction not to:
- the critic overrides a wrong policy (stale retrieval: 50% leaks to the
  critic; multi-fault: the critic takes 100%);
- the executor recomputes eligibility from facts in its input (context
  truncation: 50% leaks to the executor).

The upstream-first tie-break preserves top-1 accuracy, but compensation
dilutes β and defeats joint attribution. The planned fix is role-specific
grounding that pins decision fields to their inputs, the same mechanism
already used for `policy_text`.

### 8.3 Cost and latency

**Reference corrector**, median of 20 runs, in process:

| Case type | Corrections | Downstream replays | Time |
|---|---|---|---|
| Golden (4–5 nodes) | 4–5 | 0 (every correction is the identity) | 9–14 ms |
| Single-fault | 4–5 | 1 | 9–11 ms |
| Multi-fault (with joint fallback) | 17 | 4 | 36 ms |

**LLM corrector:**
- One LLM call per node per trial, plus retries, plus the joint fallback's
  calls when it runs.
- For the 10 cases at *T* = 1 that is about 50 calls; at *T* = 3, about
  150.
- On the free tier (15 requests/minute) that is roughly 4 and 11 minutes;
  the run is dominated by rate limiting.
- Token totals are reported per replay batch (`cost.token_usage`).

### 8.4 Test evidence

- 431 offline tests, plus the Postgres/API suites (run locally against
  Postgres 16: 0 skipped).
- Mutation checks: each safety layer and each blame mechanism
  (normalisation, tie-break, progressive repair, correct-run short-circuit)
  was disabled in turn, and each change makes tests fail.

## 9. Threats to validity

- **Toy pipeline.** Five fixed roles, deterministic agents, injected
  faults. The results establish that the mechanism is correct, not that it
  generalises (that is Phase 4: an expanded dataset).
- **Oracle corrector.** §8.1's perfect scores are an upper bound given
  correct interventions. The research claim rests on §8.2.
- **Binary correctness.** With *T* = 1, β takes coarse values (0, ½, 1).
  Graded scores need *T* > 1 or a graded correctness metric.
- **Corrector-relative blame.** A node the corrector can't improve gets no
  blame, and an over-eager corrector shifts blame downstream (compensation,
  §8.2).
- **One sample in the joint fallback,** which is stochastic with the LLM
  corrector.
- **Sequential topology.** "Upstream" and pipeline order assume a chain; a
  DAG needs topological order and a branch-aware replay.

## 10. Open items → schedule

| Item | Where |
|---|---|
| LLM-corrector compensation (pin decision fields) | follow-up before the Phase 4 evaluation |
| LLM accuracy at *T* ≥ 3, compared with naive baselines ("blame the last node") | CT-4.3.1, CT-4.3.5 |
| Runtime and cost benchmarking | CT-4.3.4 |
| Refining the blame formula based on results | CT-4.4.1 |
| Failure-type classification from replay evidence | CT-3.1 |
| Grounded explanations from replay batches | CT-3.2 |

## 11. Reproduce

```powershell
python scripts/phase2_validation.py --offline --include-multi       # engine only
python scripts/phase2_validation.py --db --include-multi            # + Postgres (stores batches)
python scripts/phase2_validation.py --include-multi                 # + HTTP API (multi needs one --db run first to seed it)
python scripts/phase2_validation.py --db --corrector llm --trials 3 --rpm 14 --out docs/results/phase2_validation_llm_t3.md
python scripts/phase2_demo.py                                       # milestone demo (CT-2.5.3)
```
