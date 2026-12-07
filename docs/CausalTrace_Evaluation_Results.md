# CausalTrace — Evaluation Results (CT-4.3)

**Tasks:** `CT-4.3.1` (attribution) · `CT-4.3.2` (classifier) · `CT-4.3.3` (explanations, human) · `CT-4.3.4` (runtime / cost) · `CT-4.3.5` (baselines)

**Code:** `evaluation/metrics.py`, `evaluation/llm_corrector_eval.py`, `evaluation/human_eval.py`, `scripts/run_evaluation.py`, `scripts/explanation_human_eval.py`

**Numbers:** [`docs/results/eval_v1_metrics.md`](results/eval_v1_metrics.md) (generated; every rate with its 95 % Wilson interval)

**Tests:** `tests/test_evaluation_metrics.py`

Dataset: the held-out eval-v1 set (`docs/CausalTrace_Evaluation_Dataset.md`). Headline numbers are on its **test** split; dev is reported separately.

This document says how to read the numbers. The numbers themselves are in the generated file.

---

## 1. How it is measured

Each item is run the way the product runs it:

1. execute the pipeline;
2. `score_trace` with a corrector;
3. tag the blamed agents with the failure classifier.

The result is compared with the item's ground truth, which never came from
CausalTrace. LLM-agent items use their **recorded** Gemini traces.

| Metric | Definition |
|---|---|
| **Top-1** | on wrong answers: the primary root cause is a true root cause |
| **Exact** | on wrong answers: the blamed set **and** the verdict (root vs joint) are right |
| **False alarm** | on items whose answer is right (golden + masked faults): CausalTrace blames an agent anyway |
| **Classifier, conditional** | predicted failure type of each true root cause that was blamed |
| **Classifier, end to end** | the same, but a missed root counts as wrong |
| **Baselines** | the same top-1 for naive attributions given the same information (the trace, and that the answer was wrong) |

## 2. The reference corrector is an oracle: read §3 with that in mind

The reference corrector "corrects" an agent by removing its fault-injection
hook. That hook is also what defines the ground truth. So for single faults
a near-perfect top-1 is **expected by construction**.

What the reference results **do** test:

- the blame formula and its tie handling;
- the joint-cause fallback;
- zero false alarms on answers that were right, including 161 masked
  faults where something *was* wrong inside;
- the classifier on new phrasings and new fault values;
- that the counterfactual replay itself is faithful.

What they **don't** test: whether the method finds causes when it doesn't
know the fault. That is the **LLM corrector** (§5): it has to infer a
correct output from the agent's input alone. Those are the method's real
numbers.

## 3. Results, reference corrector (test split, 670 items)

| | Result |
|---|---|
| Top-1 (469 wrong answers) | **100 %** (95 % CI 99.2–100) |
| Exact | 99.1 % |
| False alarms (201 right answers) | **0 %** (CI 0–1.9) |
| Joint causes found as joint | 87 % (27/31) |
| Classifier, conditional | v1: 98.2 %, macro-F1 0.985; **100 % on single faults, seen and unseen fault values alike**. v2 (CT-4.4.2): **100 %** (496/496) |
| Best naive baseline (log heuristic) | 52.5 %; CausalTrace is right on 223 items it misses, never the reverse (McNemar p ≈ 10⁻⁶⁷) |
| Other baselines | first agent 35 %, most common role 34 %, last agent 26 %, random 25 % |
| Cost | about 4.9 corrections and 1 replay per run, ≈ 20 ms per run offline |

On the LLM-agent subset (30 recorded Gemini failures), top-1, exact and the
classifier are all 30/30.

**Finding 1: replay cannot see faults in agents that never ran.** All 4
joint causes reported as single causes are the same pattern:

1. The planner misroutes the query, so **the retriever never runs** in the
   recorded trace, and its injected fault is latent.
2. Correcting the planner and replaying runs the retriever fresh, cleanly,
   because nothing in the trace records its fault. So CausalTrace blames the
   planner alone.
3. Removing the faults shows the latent retriever fault would also have
   broken the answer.

This is a real limit of counterfactual replay: an agent that did not run
leaves no trace to correct. It matters little in practice (the reported
cause, the planner, is real and fixing it is necessary), but it should be
stated.

**Finding 2: the classifier's only errors are in two-fault runs.** It
predicted `context_truncation` for 9 `other` roots in two-fault items. On
single faults it is perfect, including on fault values it never saw.

**Fixed in v2 (CT-4.4.2).** All 9 are a forced executor decision arriving
without order data, a combination the single-fault training grid never
shows. One feature (the agent renders a different decision than it
received) fixes all 9, with no new training data. The cost: a comparison
graph model generalises worse to an unseen kind of `other` fault. See
Failure Classifier doc §12.

**Finding 3: the organic bugs are out of reach for the oracle.** On the 5
organic failures (the retriever tie-break bug, no injected fault), the
reference corrector says `unattributed` every time: there is no hook to
remove. Only the LLM corrector can attribute them.

## 4. The baselines (CT-4.3.5)

Every baseline gets what CausalTrace gets: the trace and the fact that the
answer was wrong.

- **Last agent / first agent:** blame the end or the start of the pipeline.
- **Random agent:** the expected score of picking uniformly.
- **Most common root role:** the most frequent true root on the dev split
  (`tool_caller`).
- **Log heuristic:** the first agent whose output shows an error, a
  fallback, an empty tool result, an "unable to evaluate" decision or a
  "couldn't find" answer. It is the strongest baseline, and it is what a
  developer reading logs would do.

It still gets half the failures wrong. Most faults leave **no error in the
logs**:

- a stale document is a valid document;
- a hallucinated order id returns a real (wrong) order;
- a misrouted query is answered fluently.

That is the case for counterfactual replay.

## 5. LLM corrector, the method (CT-4.3.1, 4.3.4)

```powershell
python scripts\run_evaluation.py --corrector llm --limit 5    # try a few first
python scripts\run_evaluation.py --corrector llm --rpm 8      # the rest; resumes where it stopped
```

**The sample** (`evaluation/llm_corrector_eval.py`, test split, fixed):

- 6 single faults per failure type;
- 8 two-fault items (half joint);
- 8 right answers (golden + masked, for false alarms);
- all 5 organic failures;
- the 30 recorded LLM-agent failures.

That is 81 runs, about 5 corrections each, so roughly 400–500 Gemini calls
(about 1 hour at 8 calls a minute). It ran on 2026-12-07 at `--rpm 12`, over
two quota days, with no item saved from a failed provider call.

**How it runs:** the LLM is called only to correct; downstream replays use
the rule-based agents. Results go to
`data/eval/results/eval_v1_llm_corrector.jsonl`, and
`docs/results/eval_v1_metrics.md` §5 is regenerated from it, including:

- the same items scored with the reference corrector, side by side (paired
  McNemar);
- per-group scores;
- the classifier on LLM-corrector reports;
- seconds, corrections and **tokens per run** (the LLM cost for CT-4.3.4);
- every miss, listed.

### Results (81 runs, `gemini-3.5-flash-lite`, 2026-12-07)

| Set | Top-1 | Exact | False alarms | No attribution |
|---|---|---|---|---|
| Sampled dataset items (38 wrong answers, 8 right) | **92.1 %** (35/38) | 76.3 % | **0/8** | 2 |
| Organic failures (real pipeline bug, no injected fault) | **5/5** | 2/5 | — | 0 |
| LLM-agent traces (30 recorded Gemini failures) | 73.3 % (22/30) | 63.3 % | — | 6 |

- **Against the reference corrector:** on the same 38 items it scores 100 %
  vs 92.1 %. That difference isn't statistically significant (McNemar
  p = 0.25, 3 discordant items).
- **The classifier**, on the LLM corrector's reports, labels all 61 blamed
  true roots correctly.
- **Cost (CT-4.3.4):**
  - 28.8 s per run (median 24.9 s, p95 70 s) at 12 calls/min on the free
    tier, so mostly pacing;
  - 5.4 corrections per run;
  - 4,738 tokens per run: 340k prompt and 43k completion tokens over 81 runs,
    on `gemini-3.5-flash-lite`.

  Multiply by the current Flash Lite price to get money per run; the cost doc
  has no Flash Lite price yet.

**Finding 4: the LLM corrector attributes what the oracle cannot.** The
reference corrector leaves all 5 organic failures unattributed: there is no
injected fault to remove. The LLM corrector names the retriever in all 5,
having corrected the retriever's output from its input alone. These are the
only failures in the set that were not scripted, so this is the clearest
evidence that the method finds causes without knowing them.

**Finding 5: every top-1 miss is a refund, because the correct output
depends on hidden state.**

- **The numbers:** outside refunds the LLM corrector's top-1 is **45/45**;
  on refunds it is 12/23.
- **Why:** a correct `issue_refund` call needs the order total. The tool
  caller looks it up internally (`_ORDER_TABLE[...]["order_total"]`), so the
  total is **not in its recorded input**. Corrected from its input alone,
  the LLM can only guess the amount: the "corrected" refund is still wrong,
  so the run ends `unattributed` (8 of the 11 misses), or a downstream agent
  takes the blame (3).
- **What it means:** correcting an agent from its recorded input works only
  if that input contains what a correct output needs. An agent that reads
  hidden state (a database, a cache, the clock) has to have those reads
  recorded, or the corrector has to be able to repeat them in the sandbox.
- **Refinement:** noted under CT-4.4.1 (refinement after 4.3.1).

**Finding 6: downstream corrections can compensate for upstream faults.**

- **The numbers:** 12 runs have the right top-1 but share the blame 50/50
  with an extra agent.
- **Which agents:** mostly the critic on stale retrievals (including 3
  organic failures), and the executor on misrouted queries.
- **Why:** corrected alone, the LLM critic decides correctly *despite* the
  wrong policy in its input, using its own knowledge that headphones are
  electronics. That makes the critic look sufficient, so it shares the
  blame.
- **Damage so far:** the upstream-first tie-break keeps the primary root
  cause right in all 12, so top-1 is unaffected, but exact drops (stale
  retrieval: 1/6 exact). This is the compensation effect noted in Phase 2
  (Methods doc §8.2).
- **Refinement:** constrain corrections to the agent's own input (a
  corrected critic must apply the policy it was given). Noted under CT-4.4.1.

**Reading the two correctors together:** the reference corrector shows the
blame scoring is right when the correction is right. The LLM corrector shows
how often a model can produce that correction without knowing the fault:
always on these four query types, and rarely on refunds, for a reason we
can name and fix.

### Refinement: corrector prompt v2 (CT-4.4.1)

Prompt v2 changes two things:

- **Read-only data access:** the corrector of an agent that reads hidden
  data gets the same read, done again read-only. The tool caller sees the
  order record for the order id in its input, so the refund amount is no
  longer a guess (finding 5).
- **No compensation:** the corrector uses only the facts in the agent's
  input. A corrected critic must apply the policy category it was given; a
  corrected executor must not answer the query itself (finding 6).

The tests show the mechanism end to end with a scripted model: a refund
with a wrong amount becomes attributable once the amount can be read. The
real measurement re-runs, with Gemini:

- every v1 miss (11);
- every shared-blame run (12);
- 12 fixed v1 hits as a control.

```powershell
python scripts\run_evaluation.py --corrector llm --refined --rpm 12     # 35 runs, ~200 Flash Lite calls
```

`docs/results/eval_v1_metrics.md` §6 then shows the before → after on the
same runs: top-1, exact, shared blame and no-attribution per group, plus
the runs that changed.

**Result (2026-12-07; 34 of the 35 runs; one control wasn't saved after a
provider error):**

| v1 group | Runs | Top-1 v1 → v2 | Exact v1 → v2 | Shared blame v1 → v2 | No attribution v1 → v2 |
|---|---:|---|---|---|---|
| v1 misses (all refunds) | 11 | 0 → **11** | 0 → 8 | 0 → 3 | 8 → **0** |
| v1 shared blame | 12 | 12 → 12 | 0 → **11** | 12 → **1** | 0 → 0 |
| control (v1 hits) | 11 | 11 → 11 | 11 → 10 | 0 → 1 | 0 → 0 |

- **Top-1:** 11 fixed, 0 broken (McNemar p ≈ 0.001).
- **Whole sample, assuming the remaining v1 runs (all hits outside this
  re-run) behave the same under v2:** top-1 on the LLM corrector's failures
  goes from 62/73 to **73/73**.

**Both findings are confirmed as causes:**

- **Hidden state (finding 5):** with the order record readable, every
  refund miss is attributed to the right agent. All 8 unattributed runs
  are now attributed.
- **Compensation (finding 6):** with the no-compensation rule, 11 of the 12
  shared-blame runs now blame only the true root.

**What's left: the same hidden-state problem one agent later.** 4 refund
runs still share the blame with the critic, and one control
(critic truncation) now shares with the executor.

- **Why:** the critic also reads the order total internally
  (`agents/critic.py`, `_ORDER_TABLE[...]["order_total"]`) to check a refund
  amount. Its corrector can't see it, so a corrected critic can confirm a
  wrong amount.
- **Fix:** extend the read-only data access to the critic for refunds. It's
  a one-role change to `read_only_context`, recorded for the next
  refinement together with a small re-run.
- **The general rule:** every agent whose decision depends on data it
  reads must have that read available to its corrector.

## 6. Explanation quality, blind human evaluation (CT-4.3.3; completes CT-3.2.4)

```powershell
python scripts\explanation_human_eval.py --llm --rpm 12 --model gemini-3.5-flash-lite   # build the kit: template + LLM explanations
# each reviewer: copy data\eval\human_eval\scores_blank.csv to scores_<name>.csv and fill it in from sheet.md
python scripts\explanation_human_eval.py --summarize data\eval\human_eval\scores_*.csv
```

- **Sample:** 24 test items: 3 per failure type, 3 joint causes, 2
  two-root, 2 correct and 2 masked. Each is explained by every generator.
- **Blind:** every (item, generator) pair gets a random id. Reviewers see
  only the facts the generator was given and the explanation, not the run,
  the test case or which generator wrote it.
- **Scores, 1–5:**
  - **accuracy:** every statement is true of the facts;
  - **groundedness:** everything is backed by a cited fact, with no
    speculation about *why*;
  - **clarity:** which agent failed and why, in one read.

  Reviewers also copy out any unsupported claim, word for word.
- **Summary** (`docs/results/explanation_human_eval_v1.md`):
  - mean scores per generator and per verdict;
  - the share of explanations with an unsupported claim (the CT-3.2.4
    measure);
  - the share with any score ≤ 2;
  - agreement between reviewers (exact and within one point).
- **People:** at least two team members should score independently. The
  same reviews complete CT-3.2.4.
- **Kit status:** built on 2026-12-07 (`data/eval/human_eval/`: 48 blind
  entries, 24 template and 24 LLM). Scoring is pending.
- **Model:** on the free tier the LLM explanations are generated with
  `gemini-3.5-flash-lite` (500 calls/day). The product's explanation model,
  `gemini-3.6-flash`, allows only 20 a day there, and a kit needs 24–72 calls.
  So this review measures Flash Lite's explanations under the same prompt and
  guardrails; the key records the model. Repeat with the default model if
  billing is enabled.

## 7. Limits of these numbers

- **One toy pipeline:** six orders, three policies. The held-out phrasings
  and values vary it, but they don't change the domain.
- **The reference results are near-tautological for single faults (§2).**
  The method's accuracy is §5.
- **Rule-based downstream replays:** in the LLM-corrector run, replays use
  the rule-based agents, so blame on LLM-agent traces is measured against
  rule-based downstream behaviour.
- **Runtime is the generating machine's wall time:** read it as relative,
  not as a benchmark.
- **Small cells have wide intervals:** a few cells are small (e.g. 22 stale
  retrievals, 31 joint causes). Their intervals are printed; read those, not
  the point estimate.
