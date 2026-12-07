# CausalTrace — Evaluation Dataset (CT-4.2)

**Tasks:** `CT-4.2.1` (strategy) · `CT-4.2.2` (public traces: skipped, see §1) · `CT-4.2.3` (the set) · `CT-4.2.4` (ground truth) · `CT-4.2.5` (held out from the classifier)

**Code:** `evaluation/dataset.py`, `evaluation/llm_subset.py`, `scripts/build_eval_dataset.py`

**Data:** `data/eval/eval_v1.jsonl` (committed, 842 items); generated summary: [`docs/results/eval_dataset_v1.md`](results/eval_dataset_v1.md)

**Tests:** `tests/test_eval_dataset.py`

This is the dataset the Phase 4 metrics (`CT-4.3`) are computed on.

---

## 1. Decision: self-built, with an LLM-agent subset (CT-4.2.1)

| | Self-built (chosen) | Public traces (AgentBench / WebArena) |
|---|---|---|
| Ground truth | Exact: we inject the fault, so we know the agent and the type | Traces record *that* a task failed, not *which step* caused it; labels by hand, slow and debatable |
| Replayable by CausalTrace | Fully (re-run agents, sandbox, corrector) | Mostly not: downstream steps are web actions against live sites; partial replay at best |
| Effort / schedule risk | Moderate / low | 2–3× / high (CT-4.3 waits on it) |
| Shows | Accuracy under controlled, reproducible conditions; classifier on held-out variations | External validity ("works on agents we didn't build") |
| Main weakness | Our own pipeline and fault hooks | Small, noisy, weakly labelled |

Chosen: **self-built**. External validity is addressed by:

- **An LLM-agent subset (§6):** real model behaviour, not scripted rules.
- **Held-out phrasings, fault values and two-fault combinations (§3):** the
  classifier never saw them.
- **Organic failures (§4):** bugs of the pipeline itself, with no fault
  injected.

**CT-4.2.2 (public traces) is skipped.** A small public pilot can be added
later as a case study, not as a headline metric (§8).

## 2. What's in it

`python scripts/build_eval_dataset.py` builds it in seconds, deterministically, with no LLM. Current counts:

| | Items |
|---|---:|
| Golden (no fault; expected verdict `not_failed`) | 58 |
| Organic failures (clean pipeline wrong; expected root cause retriever) | 5 |
| Single fault, answer wrong (expected `root_cause` at the hooked agent) | 485 |
| Single fault, answer still right: **masked** (expected `not_failed`) | 161 |
| Two faults, labelled (expected root cause(s) by fault removal) | 104, of which 40 `joint_cause` |
| Two faults, masked (expected `not_failed`) | 29 |
| **Total** | **842** (`test` 671 · `dev` 171) |

Single faults by type: hallucinated tool argument, schema mismatch, stale
retrieval, context truncation and `other`, on all five agents. 247 of them
use a fault value the classifier never saw. Per-hook and per-combination
tables are in the generated summary.

Every item has:

- the query and its independent oracle check (`correctness_check_*`, from
  `classifier.scenarios.expected_check`);
- its faults: hook, value, taxonomy label, and `seen_value`;
- its labels: `expected_verdict`, `expected_roots`,
  `expected_failure_types`, `label_method`, and for two faults the
  `minimal_removals`;
- its split.

`item.as_test_case()` is the shape `score_trace` takes.

## 3. Held out from the classifier (CT-4.2.5)

The failure classifier was trained on the 1,437-scenario grid of `classifier/scenarios.py`. The evaluation set is held out from it by construction, and the tests check it:

- **Every query is a new phrasing.** No eval query string occurs in the
  training grid, so every eval base query is a group the classifier never
  saw. The new phrasings keep the keywords the toy planner routes on.
- **Fault values are new where the hook allows it:**
  - invented order ids: a digit swap and a near miss, e.g. `1024`, `10420`;
  - new malformed amounts (`USD 49.99`, `49.99$`, `approx. 49.99`) and new
    wrong amounts (×2, −1, `1.0`);
  - new field cuts and forced decisions.

  Where the hook offers no new value (3 policy documents, 5 query types),
  the value is reused and the fault is marked `seen_value: true`, so CT-4.3
  can report seen and unseen values separately.
- **Two-fault items:** the training grid has none.
- **Splits:** by base query, about 30 % `dev` (CT-4.4 may tune on it) and
  70 % `test` (reported once).

## 4. Ground truth (CT-4.2.4)

**Labels never come from CausalTrace's output.** The classifier's training
set kept only runs the engine attributed correctly. Doing that here would
grade the engine on runs pre-selected to be right. Each kind has its own
rule:

| Kind | Rule |
|---|---|
| golden | Clean run, oracle-checked → `not_failed`. If the **clean** pipeline is already wrong, the base query is invalid and dropped (but see organic) |
| single | **By construction:** the hooked agent is the root cause, with the hook's taxonomy label. If the answer is still right, the item is **masked** → `not_failed`, a false-positive test |
| multi | **By fault removal:** re-run with each subset of the two faults removed. The minimal removals that make the answer right define the truth: only `{a}` → root cause `a`; `{a}` and `{b}` each → both are root causes; only `{a, b}` → `joint_cause`. Removing a fault is a different intervention from CausalTrace's output correction, so the label is independent of the method under test |
| organic | The clean pipeline is wrong with **no fault injected**. Labelled by intervention: forcing the oracle's document at the retriever makes the answer right → root cause retriever (`stale_retrieval`) |

The tests re-check the labels by re-running the pipeline (40 sampled single
faults, 20 masked, every two-fault item, every organic item), never by
calling CausalTrace.

**A finding: the toy pipeline has a real bug.** Five new phrasings are
answered wrong by the clean pipeline. "Is it too late to return order #1088
(a gift card)?" gets "Yes, eligible for return". The retriever's keyword
scores tie: "return" matches the 30-day policy, and "gift card" matches the
gift-card policy, once each. The first document wins the tie, so the wrong
policy is returned. These are kept as **organic** failures, the most
realistic items in the set.

The **reference corrector cannot fix them**: it only strips injected faults,
and there are none. So the organic items evaluate the **LLM corrector** (the
research method), and CT-4.3 must report them separately. The pipeline bug
is deliberately **not fixed**: fixing it would remove the only failures that
weren't scripted.

## 5. Using it (CT-4.3)

```python
from evaluation.dataset import load_eval_items
items = [i for i in load_eval_items() if i.split == "test"]
for item in items:
    case = item.as_test_case()            # query, pipeline_kwargs, oracle check, ground truth
    # run_case(case) -> trace; score_trace(trace, corrector, case) -> compare with
    # item.expected_verdict / expected_roots / expected_failure_types
```

`python scripts/build_eval_dataset.py --check` (and the test suite) fails if the committed file and a fresh build differ.

## 6. LLM-agent subset (CT-4.2.3)

```powershell
python scripts/build_eval_dataset.py --llm --limit 5     # try a few first
python scripts/build_eval_dataset.py --llm --rpm 10      # the rest, <= 10 Gemini calls a minute; resumes
```

- **Selection:** fixed, `test` split only: the organic items in that split,
  6 golden, and up to 6 labelled single faults per failure type. That is 37
  items in eval-v1: about 70 pipeline runs, about 250 Gemini calls.
- **`--rpm` caps Gemini calls, not items.** An item makes 4–8 calls. Set
  it to your key's per-minute limit.
- **What runs:** the same items with the agents calling Gemini. Every run's
  **trace is recorded** (`data/eval/eval_v1_llm.jsonl`), because LLM runs
  aren't reproducible, so CT-4.3 replays the recorded traces.
- **Labels:** re-derived under the LLM with the same rules (§4). A base
  query the LLM pipeline answers wrong is `invalid_clean`. An organic bug
  the LLM retriever doesn't have is `not_reproduced`.
- **Silent fallbacks:** an agent that **fell back** to its rule-based path
  (LLM error or timeout) makes the item `llm_fallback`, excluded from LLM
  metrics, so a failed call never passes as an LLM run.
- **Robustness:**
  - `PacedClient` retries temporary provider errors (429 with the server's
    hint, 503 / overloaded, timeouts) with backoff, before an agent ever
    falls back;
  - one progress line per item, with the fallback reason when there is one;
  - every finished item is saved immediately, so a rerun resumes;
    `llm_fallback` items count as unfinished and are retried;
  - a clean run that fell back is never reused for the query's other items;
  - it stops after 3 failed items in a row;
  - each Gemini call times out after `LLM_TIMEOUT_S` (default 90 s). This is
    new in `api/config/llm_client.py`, and it also protects the dashboard's
    LLM buttons, which could previously hang on a silent call.

### Generated (2026-12-07, `gemini-3.5-flash-lite`, `data/eval/eval_v1_llm.jsonl`)

| | Items |
|---|---:|
| Golden, answered right by the LLM pipeline (`not_failed`) | 6 |
| Single fault, answer wrong (root cause = the hooked agent) | 30: 6 per failure type |
| Single fault, masked | 0 |
| Organic, `not_reproduced` | 1 |
| LLM fallbacks | 0 |

- **Traces:** 36 recorded, with 105 agent steps answered by Gemini. The
  tool caller is rule-based, and some agents had their output forced by a
  fault setting, so those steps have no model.
- **Every injected fault broke the LLM pipeline's answer.** The rule-based
  pipeline masks about a quarter of the same kinds of fault.
- **The organic retriever bug does not occur with the LLM retriever:** the
  gift-card policy question is answered correctly. The bug belongs to the
  keyword path.
- **First attempt:** at `--rpm 10` per *item* (before the fix), 23 of 32
  items fell back on rate limits.
- **The fixed run:** pacing per *call* at `--rpm 8`, with retries, finished
  all 23 in about 13 minutes (≈ 20–50 s per item). One `503 overloaded` was
  retried and succeeded.

`tests/test_eval_dataset.py` checks the committed file:

- every selected item is present exactly once, with no fallbacks;
- labels match how each item was built;
- every labelled item carries a recorded trace with Gemini-answered steps.

## 7. Limitations

- **The domain is narrow:** one toy pipeline with six fixture orders and
  three policy documents. The new phrasings and values vary it, but they
  don't change the domain.
- **Some values are reused:** stale retrieval and planner misroutes reuse
  the training values (only 3 documents, 5 query types). The `seen_value`
  flag makes this visible in the metrics.
- **The classes are unbalanced:** `other` is the largest class (planner
  misroutes into every other query type), and stale retrieval the smallest
  (28 labelled). CT-4.3 should report per-class and macro scores.
- **Many faults are masked:** about a quarter of single faults (most critic
  field cuts) don't change the answer. They are kept as false-positive
  tests, not discarded.
- **Fault-removal labels define cause as "the injected fault":** that
  matches how the faults were made, but it is one definition among several
  for actual causation.

## 8. Open items → schedule

| Item | Where |
|---|---|
| Metrics on this set: attribution, classifier, cost, baseline | `CT-4.3.1`–`4.3.5` |
| Optional public pilot (a few AgentBench / WebArena traces, hand-labelled, partial replay) as a case study | after `CT-4.3`, if time allows |
| The retriever tie-break bug (§4): document as a known limitation, or fix in a later pipeline version (that changes the training grid) | decide before the paper |
