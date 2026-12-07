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
| Classifier, conditional | 98.2 %, macro-F1 0.985; **100 % on single faults, seen and unseen fault values alike** |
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
(about 1 hour at 8 calls a minute).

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
