# CausalTrace — Blame Scoring

**Tasks:** `CT-2.3.1` (every-node loop) · `CT-2.3.2` (formula) · `CT-2.3.3` (full-trace computation) · `CT-2.3.4` (ground-truth validation) · `CT-2.3.5` (edge cases)
**Code:** `causal_engine/blame.py`
**Tests:** `tests/test_blame_scoring.py` · **Script:** `scripts/validate_blame.py`

---

## 1. What it produces

```python
from causal_engine.blame import score_trace
from causal_engine.intervention import ReferenceCorrector   # or LLMCorrector(client)

report = score_trace(trace, ReferenceCorrector(), test_case, trials=1)
report.verdict              # "root_cause"
report.primary_root_cause   # "retriever"
report.percentages()        # {"planner": 0.0, "retriever": 100.0, "tool_caller": 0.0, ...}
report.to_dict()            # JSON for CT-2.4.2 persistence / the dashboard
```

`trace` is an in-memory `Trace` or a trace dict loaded from Postgres.
`test_case` is any mapping with `correctness_check_type` and
`correctness_check_spec` (a `CASES` entry or a `test_cases` row).

---

## 2. The loop (CT-2.3.1)

`intervene_each_node()` runs the CT-2.1 single-node test on every node the
trace recorded, in pipeline order. Stages that never ran (e.g. the retriever
on an order-status query) are not tested. For each node:

1. `corrector.correct(node, trace)` produces the corrected output.
2. If the corrector judged the node already correct (`Intervention.changed`
   is False), **no replay runs**. Setting a node to the value it already had
   is the identity intervention, so the outcome is the original outcome by
   definition. This saves cost, especially for LLM-mode replays.
3. Otherwise `replay_from()` re-executes everything downstream (through the
   CT-2.2 sandbox), and `compare_outcome()` judges the final answer with the
   same check that judged the original.

This repeats `trials` times per node. Deterministic correctors (reference,
manual) need 1. A stochastic corrector (the LLM) should use 3–5 to get
graded scores.

---

## 3. The formula (CT-2.3.2)

For each node *i* with *n_i* valid trials (trials where the corrector
produced an output):

```
sufficiency_i = fixes_i / n_i                       ∈ [0, 1]
blame_i       = sufficiency_i / Σ_j sufficiency_j   (when Σ > 0)
```

- **`sufficiency_i`** estimates the probability that correcting node *i*
  alone makes the final answer correct, given that the run failed. This is
  an empirical *probability of sufficiency* (Pearl's PS), taken over the
  corrector's distribution of corrected outputs.
- **`blame_i`** normalises those values to shares that sum to 1. That is
  what the dashboard shows as "Retriever 82%".
- Both are stored. Normalising hides absolute strength: a node that fixes 1
  trial in 10 still gets 100% if nothing else ever fixes. `sufficiency`
  keeps that visible for the explanation layer (CT-3.2) and for Phase 4
  evaluation.
- Trials where the corrector failed (`CorrectionError`) are left out of
  *n_i*. They are neither fixes nor non-fixes.

`compute_blame()` is a pure function of the evidence, so the formula can be
unit-tested on synthetic evidence independently of replay.

---

## 4. Verdicts and edge cases (CT-2.3.5)

| Situation | Verdict | Blame |
|---|---|---|
| The run was correct | `not_failed` | All 0. The loop still runs and reports `breaks` (a "correction" that made a correct run wrong) as a corrector-quality signal, never as blame |
| At least one node fixes the run on its own | `root_cause` | Split by sufficiency |
| Several nodes fix it on their own | `root_cause` | Split by sufficiency; `contributors` lists all of them, highest first |
| Tie at the top | `root_cause`, `tie: true` | All tied nodes are in `root_causes`; `primary_root_cause` is the **most upstream** one (`tie_break: "upstream_first"`) |
| No single node fixes it, but fixing a set of nodes together does | `joint_cause` | Split equally across the necessary members (see below) |
| Not even the joint repair fixes it | `unattributed` | All 0 |
| Nothing attributed, and the corrector failed on at least one node | `inconclusive` | All 0 (the untested node can't be ruled out) |

**Why upstream wins ties.** If fixing an upstream node is enough, then a
downstream node that also "fixes" the answer is compensating for bad input,
not originating the error. The LLM corrector is also told not to compensate
(CT-2.1.2), so ties should be rare in practice.

**Joint fallback: why faults mask each other.** In the multi-fault test
case, the retriever returns the gift-card policy (0-day window) for a
blender, and the critic's view has `order_date` truncated. Either fault
alone produces "not eligible", so:

- correcting the retriever alone: the critic is still truncated, so the
  answer is still "No";
- correcting the critic alone: **the corrector sees nothing to change**.
  With a gift-card policy, a healthy critic also says "not eligible". The
  critic's fault is invisible given its input.

Testing nodes one at a time can't attribute this run, and collecting "every
node the corrector changed" would find only the retriever. So
`repair_jointly()` corrects progressively:

1. Walk the pipeline in order. Correct each node *given the input it gets in
   the already-repaired world*, replay, and stop once the answer is correct.
   This gives a jointly sufficient set *R* (here: retriever, then the critic,
   whose fault became visible once the policy was right).
2. Test each member of *R* for necessity: repeat the walk with that node
   left uncorrected. Members whose omission breaks the fix are necessary.
3. Blame = 1/|necessary| each. If no member is individually necessary
   (redundant faults), the blame is split across *R*.

Cost is at most |R| + 1 walks with |R| ≤ 5, and the fallback only runs when
no single node fixes the run. It is a bounded way of handling multiple
contributors, not general combinatorial attribution, which stays out of v1
scope (scope doc §4).

---

## 5. The report (CT-2.3.3)

`BlameReport.to_dict()` contains:

- **Run level:** `run_id`, `test_case_name`, `original_correct`, `verdict`,
  `root_causes`, `primary_root_cause`, `contributors`, `tie`, `tie_break`,
  `corrector`, `trials_per_node`, `joint` (with the repair walk,
  leave-one-out results and its own cost), `cost` (`n_corrections`,
  `n_replays`, `token_usage`, for CT-4.3.4; since CT-2.5 these totals
  include the joint fallback's corrections and replays), and
  `suppressed_side_effects` (CT-2.2).
- **Per node:** `blame`, `sufficiency`, `fixes`, `breaks`, `trials`,
  `valid_trials`, `changed`, `influence` (share of trials where the final
  output changed at all, a diagnostic for unattributed runs), `rank`, and
  the representative trial's `corrected_output`,
  `outcome_after_intervention` and `model_used`. These last three are
  exactly the `replay_results` columns CT-2.4.2 will write, together with
  `blame_score` = `blame`.

---

## 6. Validation against ground truth (CT-2.3.4)

`python scripts/validate_blame.py` (reference corrector):

| Case | Verdict | Planner | Retriever | Tool caller | Critic | Executor | Expected | Result |
|---|---|---|---|---|---|---|---|---|
| golden-1 … golden-5 | not_failed | 0 | 0 | 0 | 0 | 0 | no blame | PASS ×5 |
| injected-hallucinated-tool-arg-1 | root_cause | 0 | – | **100** | 0 | 0 | tool_caller | PASS |
| injected-schema-mismatch-1 | root_cause | 0 | – | **100** | 0 | 0 | tool_caller | PASS |
| injected-stale-retrieval-1 | root_cause | 0 | **100** | 0 | 0 | 0 | retriever | PASS |
| injected-context-truncation-1 | root_cause | 0 | 0 | 0 | **100** | 0 | critic | PASS |
| injected-multi-fault-1 | joint_cause | 0 | **50** | 0 | **50** | 0 | retriever + critic | PASS |

The top-blamed node matches the ground truth on 4 of 4 injected cases. No
correct run receives blame (0 of 5 false positives).

**Caveat for the paper.** The reference corrector is an oracle: it removes
the injected fault, so these results show the *scoring* is right, given
correct interventions. Whether the *LLM corrector* finds those interventions
is the research question: run
`python scripts/validate_blame.py --corrector llm --trials 3` (needs
`GEMINI_API_KEY`). That comparison belongs to CT-4.3.1.

**First LLM-corrector run** (`--corrector llm --trials 1 --injected-only`,
`gemini-3.5-flash-lite`, 2026-12-06):

- **Single-fault cases:** the primary root cause was right on **4 of 4**.
  Stale retrieval came out retriever 50% / critic 50%: the LLM's critic
  "correction" overrode the wrong policy (compensation), and the
  upstream-first tie-break still named the retriever.
- **Multi-fault case:** not measured. The free tier's 15 requests per minute
  was exceeded and every correction failed, so the verdict was
  `inconclusive`. The corrector now waits out 429s using the server's retry
  hint, and `--rpm 14` paces calls.
- **Compensation is the main LLM-corrector weakness.** The executor and
  critic can recompute eligibility from facts in their input, despite the
  prompt telling them not to compensate. The planned fix is role grounding
  that pins the decision fields, in the same way `policy_text` is pinned
  today.

**Mutation check.** Each mechanism was deliberately broken and the blame
tests re-run: no normalisation → 1 failure; downstream-first tie-break → 3;
no progressive repair → 3; correct runs not short-circuited → 9.

---

## 7. Limitations

- **Binary outcomes.** The correctness checks are pass/fail, so with a
  deterministic corrector blame is 0, 50 or 100%-style. Graded scores need
  `trials > 1` with a stochastic corrector, or a graded correctness metric
  (future work).
- **Blame is relative to the corrector.** A node the corrector can't
  improve gets no blame. Comparing corrector quality is part of CT-4.3.
- **Free-tier rate limits.** A full LLM run makes roughly 40–150 calls;
  use `--rpm 14` on the free tier. 429s are waited out automatically (up
  to 5 per correction).
- **The joint fallback samples once.** With a stochastic corrector, the
  progressive repair uses one sample per node.
- **Sequential topology.** "Upstream" and "pipeline order" assume v1's fixed
  five-stage chain. A DAG generalisation would use topological order.

---

## 8. Paper-ready summary

> For a failed run, CausalTrace intervenes on each agent's output in turn,
> replacing it with a schema-constrained correction, and re-executes the
> downstream pipeline in a side-effect-free sandbox. A node's *sufficiency*
> is the fraction of its interventions that make the final answer correct:
> an empirical probability of sufficiency under the corrector's intervention
> distribution. Blame is sufficiency normalised across nodes. Ties resolve
> to the most upstream node, on the grounds that downstream "fixes" of
> upstream errors are compensation. When no single intervention suffices,
> because faults can mask one another, CausalTrace repairs nodes
> progressively in pipeline order until the output is correct, and splits
> blame among the members that leave-one-out testing shows to be necessary.
> On the toy pipeline, with oracle interventions, the top-blamed node
> matched the injected fault in 4 of 4 single-fault scenarios. A two-fault
> scenario was attributed 50/50 to both faults, and no correct run received
> blame.
