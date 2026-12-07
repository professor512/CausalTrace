# CausalTrace — Phase 4 Evaluation Report (CT-4.6.1)

**Status:** internal report, written as the skeleton of the paper's
**Results** section. Section numbers, table numbers and figure numbers are
meant to carry over. Every number comes from a generated, committed file
(the source is noted under each table) and can be re-derived with the
commands in §9.

**Companion docs:**
- [Evaluation Results](CausalTrace_Evaluation_Results.md): how to read each metric.
- [Evaluation Dataset](CausalTrace_Evaluation_Dataset.md): what's in eval-v1.
- [`docs/results/eval_v1_metrics.md`](results/eval_v1_metrics.md): every rate with its 95 % Wilson interval.

---

## 0. Results in one paragraph (draft abstract sentences)

On a held-out set of 670 runs of a five-agent customer-support pipeline,
counterfactual replay with an oracle corrector identifies the root-cause
agent of every failure (469/469) and never blames an agent when the answer
is right (0/201). The best log-reading heuristic finds 52.5 %. That
validates the attribution machinery. With a corrector that does **not** know
the fault (an LLM inferring each agent's correct output from its input), the
method finds the root cause in 92 % of sampled failures. It also finds 5/5
failures caused by a real pipeline bug, which the oracle can't attribute at
all. Every miss traced to one cause: hidden state the corrector couldn't
see. Giving the corrector read-only access to that state fixed all 11
misses and broke none (p ≈ 0.001), for an estimated 73/73 on the LLM
corrector's sample. A failure classifier labels the blamed agent's failure
type correctly in 100 % of held-out cases (496/496).

## 1. Research questions

| RQ | Question | Answered in |
|---|---|---|
| **RQ1** | Given a correct correction, does counterfactual replay blame the right agent and stay silent on correct runs? | §4.1 |
| **RQ2** | Does it beat what a developer can do with the logs alone? | §4.2 |
| **RQ3** | Does it work when the correction must be *inferred* (no knowledge of the fault)? | §4.3 |
| **RQ4** | Can the failure type of a blamed agent be classified, including fault values never seen in training? | §4.4 |
| **RQ5** | What does attribution cost (corrections, replays, time, tokens)? | §4.5 |
| **RQ6** | Are the generated explanations accurate and grounded, as judged by people? | §4.6 (pending) |

## 2. Experimental setup

**System under test.** A five-agent pipeline: planner → retriever → tool
caller → critic → executor. It answers order-status, refund,
return-eligibility and policy questions over a fixed order table and policy
store. Every agent's input and output is recorded as a trace (a DAG).

**Dataset: eval-v1** (842 items: test 671, dev 171; built deterministically).

| Item kind | Items | Expected verdict |
|---|---:|---|
| Golden (no fault) | 58 | not_failed |
| Single fault, answer wrong | 485 | root_cause at the faulty agent |
| Single fault, masked (answer still right) | 161 | not_failed |
| Two faults, labelled by fault removal | 104 (40 joint) | root_cause / joint_cause |
| Two faults, masked | 29 | not_failed |
| Organic (pipeline bug, no fault injected) | 5 | root_cause: retriever |

Faults cover five types (hallucinated tool argument, schema mismatch, stale
retrieval, context truncation, other) on all five agents. 247 single faults
use a fault value the classifier never saw. A separate **LLM-agent subset**
of 36 traces records real Gemini agents (30 failures, 6 correct).

**Ground truth** never comes from CausalTrace. It comes from construction
(which hook was set) and fault removal (which removals make the answer
right). Organic items are labelled by intervention.

**Correctors.**
- *Reference (oracle):* removes the agent's fault hook. The right correction
  by construction, so it isolates the replay and scoring machinery (RQ1).
- *LLM (the method):* `gemini-3.5-flash-lite` produces the agent's correct
  output from its recorded input alone (RQ3). The prompt went v1 → v2 in
  CT-4.4.1 and v3 in CT-4.5.4.

**Metrics.**
- *Top-1:* the primary root cause is a true root.
- *Exact:* the blamed set and the verdict are both right.
- *False alarm:* an agent is blamed on a correct run.
- *Classifier:* conditional (blamed roots) and end to end (a missed root
  counts as wrong).

Rates carry 95 % Wilson intervals. Paired comparisons use exact McNemar
tests.

**Baselines** get the same information as CausalTrace (the trace and the
fact that the answer is wrong):
- last agent;
- first agent;
- a uniformly random agent;
- the most common root role on dev;
- a log heuristic: the first agent whose output shows an error, a fallback
  or an empty result.

## 3. Headline numbers (Table 1)

| | Reference corrector (oracle) | LLM corrector v1 | LLM corrector v2 |
|---|---|---|---|
| Top-1, test failures | **100 %** (469/469; 99.2–100) | **92.1 %** (35/38; 79.2–97.3) on the sample | 73/73 est. on the whole sample¹ |
| False alarms | **0 %** (0/201; 0–1.9) | 0/8 | — |
| Organic failures attributed | 0/5 (no hook to remove) | **5/5** | 5/5 |
| LLM-agent traces, top-1 | 30/30 | 73.3 % (22/30) | all refund misses fixed |
| Best baseline (log heuristic) | 52.5 % (246/469) | | |

¹ v2 re-ran every v1 miss, every shared-blame run and 11 controls (34
runs); the other v1 runs were all hits and are assumed unchanged. §4.3.

*Source: `docs/results/eval_v1_metrics.md` §1, §3, §5, §6.*

## 4. Results

### 4.1 RQ1: attribution with a correct correction (Table 2)

| Metric (test split) | Value |
|---|---|
| Top-1 (469 wrong answers) | 100.0 % (469/469; 99.2–100.0) |
| Exact | 99.1 % (465/469; 97.8–99.7) |
| Verdict accuracy (all 670) | 99.4 % (666/670) |
| False alarms (201 right answers, incl. masked faults) | 0.0 % (0/201; 0.0–1.9) |
| Joint causes found as joint | 87.1 % (27/31; 71.1–94.9) |
| Dev split: top-1 / false alarms | 100 % (120/120) / 0 % (0/47) |

Top-1 is 100 % in every breakdown: each failure type, each of the 7 fault
hooks, and seen vs unseen fault values.

**Reading.** With the oracle, single-fault top-1 is expected by
construction. What this result does establish:
- the blame formula and its tie-break are right;
- the joint-cause search finds the smallest sufficient set;
- replay is faithful: re-running downstream agents reproduces their
  behaviour;
- masked faults (161) don't trigger false alarms.

**Finding F1: replay can't see faults in agents that never ran.** The 4
joint causes reported as single all follow one pattern. The planner
misroutes the query, so the retriever never runs. Correcting the planner
runs the retriever fresh, without its latent fault. The planner blame is
real, but it's incomplete.

### 4.2 RQ2: against log-reading baselines (Table 3, Figure 1)

| Method | Top-1 (469 failures) |
|---|---|
| **CausalTrace** | **100.0 %** |
| Log heuristic | 52.5 % (47.9–56.9) |
| First agent | 35.2 % |
| Most common root role | 34.3 % |
| Last agent | 26.2 % |
| Random agent (expected) | 24.6 % |

Paired with the log heuristic, CausalTrace alone is right on 223 items and
the heuristic alone on none (exact McNemar p = 1.5 × 10⁻⁶⁷).

**Reading.** Half of all failures leave no error in any agent's output:
- a stale policy is a valid document;
- a hallucinated order id returns a real order;
- a misrouted query is answered fluently.

Only an intervention reveals them. That is the core argument for
counterfactual replay over observability.

### 4.3 RQ3: the method without knowledge of the fault (Table 4)

81 runs, fixed sample: 6 single faults per type, 8 two-fault items, 8
correct runs, all 5 organic failures and the 30 recorded LLM-agent
failures.

| Set | Top-1 | Exact | False alarm | Unattributed |
|---|---|---|---|---|
| Sampled dataset items | 92.1 % (35/38) | 76.3 % | 0/8 | 2 |
| Organic failures | **5/5** | 2/5 | — | 0 |
| LLM-agent traces | 73.3 % (22/30) | 63.3 % | — | 6 |

On the same 38 items, reference 100 % vs LLM 92.1 % isn't a significant
difference (McNemar p = 0.25).

**Finding F2: the method attributes failures the oracle can't.** The organic
failures have no injected fault, so the oracle has nothing to remove. The
LLM corrector names the retriever in all five, reconstructing the right
document from the query. These are the only unscripted failures in the set.

**Finding F3: every miss is caused by hidden state.** Outside refunds,
top-1 is 45/45. On refunds it is 12/23. A correct refund needs the order
total, which the tool caller reads internally and the trace doesn't record.
Corrected from its input alone, the amount can only be guessed.

**Finding F4: downstream corrections compensate for upstream faults.** In
12 runs the right agent is blamed but shares the blame 50/50, typically
with the critic. A corrected critic reaches the right decision *despite*
the stale policy in its input, using world knowledge. Top-1 survives (the
tie-break prefers upstream); exact suffers.

**Refinement (CT-4.4.1, Table 5).** Prompt v2 makes two changes:
1. It gives a corrector the same read-only data reads its agent makes
   (against F3).
2. It forbids using facts outside the agent's input (against F4).

| v1 group | Runs | Top-1 v1 → v2 | Exact v1 → v2 | Shared blame v1 → v2 | Unattributed v1 → v2 |
|---|---:|---|---|---|---|
| v1 misses (all refunds) | 11 | 0 → **11** | 0 → 8 | 0 → 3 | 8 → **0** |
| v1 shared blame | 12 | 12 → 12 | 0 → **11** | 12 → **1** | 0 → 0 |
| Controls (v1 hits) | 11 | 11 → 11 | 11 → 10 | 0 → 1 | 0 → 0 |

11 fixed, 0 broken (McNemar p = 0.00098). Both findings are thus confirmed
as causes, not correlates. The remaining shared blame (4 runs) is the same
hidden-state pattern one agent later: the critic also reads the order total.
Prompt v3 (CT-4.5.4) extends the read to the critic for refunds. It's
tested offline only and **not yet measured with the LLM**.

**General lesson (for the Discussion).** Correction from recorded input
works only when that input contains what a correct output needs. Any agent
that reads state (a database, a cache, the clock) must have those reads
either recorded in the trace or repeatable read-only in the sandbox.

### 4.4 RQ4: failure classification (Table 6)

| View (held-out test split) | Accuracy | Macro-F1 |
|---|---|---|
| Conditional (blamed true roots), classifier v2 | **100 %** (496/496) | 1.000 |
| End to end (a missed root = wrong) | 99.2 % (496/500) | 0.989 |
| Seen / unseen fault values | 100 % / 100 % | — |
| On LLM-corrector reports | 100 % (61/61) | 1.000 |
| *Classifier v1, conditional* | *98.2 %* | *0.985* |

v1's only errors were 9 two-fault runs: a forced executor decision arriving
without order data, labelled `context_truncation` instead of `other`. One
added feature in v2 (the agent renders a different decision than it
received) fixes all 9 without new training data. The trade-off is recorded
in the Failure Classifier doc §12: a graph-model comparison generalises
worse to an unseen kind of `other`.

### 4.5 RQ5: cost (Table 7)

| | Reference corrector | LLM corrector |
|---|---|---|
| Corrections per run (mean / max) | 4.9 / 18 | 5.4 / 14 |
| Replays per run (mean) | 1.02 | — |
| Time per run | ≈ 15–20 ms (offline) | 28.8 s mean, 24.9 s median, 70 s p95 (free tier, 12 calls/min: mostly pacing) |
| Tokens per run | 0 | 4,738 (340k prompt + 43k completion over 81 runs) |

Scaling (CT-4.5.2): one trial needs ~n²/2 agent re-executions for n agents,
but corrections are linear in n. With an LLM corrector, the provider's
latency dominates, so cost is linear in the number of corrections.

### 4.6 RQ6: explanation quality (Table 8: pending)

Blind human review of 24 items × 2 generators (template and LLM) on
accuracy, groundedness and clarity (1–5), plus unsupported claims. The kit
is built (`data/eval/human_eval/`). **Team scoring is pending** (CT-4.3.3,
which also completes CT-3.2.4). Table to fill after scoring:

| Generator | Accuracy | Groundedness | Clarity | Any unsupported claim | Any score ≤ 2 |
|---|---|---|---|---|---|
| Template | | | | | |
| LLM (`gemini-3.5-flash-lite`) | | | | | |

Inter-rater agreement (exact / within 1): ___

## 5. Threats to validity

- **One domain, one pipeline:** six orders and three policies. Held-out
  phrasings, values and combinations vary the inputs, not the domain.
- **Self-built, injected faults:** they're realistic in kind but chosen by
  us. The organic failures and LLM-agent traces are the partial answer, and
  they're small (5 and 30).
- **The oracle result is near-tautological for single faults.** RQ3 holds
  the method's real accuracy, on a sample of 81 with wide intervals
  (e.g. 79–97 % for top-1).
- **The v2 whole-sample figure (73/73) is an estimate.** It assumes the v1
  hits not re-run behave the same. The controls (11/11 top-1) support it.
- **Rule-based downstream replays** in the LLM-corrector runs, including on
  LLM-agent traces.
- **The LLM-corrector prompt was refined on the same sample it's scored on**
  (v1 misses → v2). A fresh sample is needed for an unbiased v2 number.
  *Do this before the paper* (Phase 5).
- **Five fixed agent roles:** the replay engine doesn't yet generalise to
  arbitrary agent graphs (Performance doc §3–4).

## 6. Figures for the paper

| Fig. | Content | Data |
|---|---|---|
| 1 | Top-1 by method: CausalTrace vs 5 baselines, with Wilson intervals | Table 3 |
| 2 | The 3-screen dashboard on the stale-retrieval run: coloured DAG with the root-cause ring, explanation, drill-down | screenshots from the Phase 4 demo |
| 3 | LLM corrector v1 → v2: per group top-1/exact, before/after | Table 5 |
| 4 | Where the oracle and the method differ: organic 0/5 vs 5/5; refunds before/after read access | Tables 4–5 |

## 7. Still open before the paper (Phase 5)

1. **Explanation human eval** (CT-4.3.3 → 4.4.3), Table 8.
2. **A fresh LLM-corrector sample with prompt v3** (removes the
   refined-on-test bias; measures the critic fix).
3. Optional: repeat RQ3 with the product's model (`gemini-3.6-flash`) if
   billing is enabled, and with multiple trials.
4. Optional: one external case study (CT-4.2.2 was skipped), as an
   illustration, not a headline metric.

## 8. Mapping to schedule tasks

RQ1/RQ2: CT-4.3.1, 4.3.5 · RQ3: CT-4.3.1, 4.4.1 · RQ4: CT-4.3.2, 4.4.2 ·
RQ5: CT-4.3.4, 4.5.2 · RQ6: CT-4.3.3, 3.2.4.

## 9. Reproduce

```powershell
python scripts\build_eval_dataset.py                    # eval-v1 (deterministic, seconds)
python scripts\run_evaluation.py                        # RQ1, RQ2, RQ4, RQ5 (reference): regenerates eval_v1_metrics.md
python scripts\run_evaluation.py --corrector llm --rpm 12            # RQ3 v1 (resumes; needs GEMINI_API_KEY)
python scripts\run_evaluation.py --corrector llm --refined --rpm 12  # RQ3 v2
python scripts\explanation_human_eval.py --summarize data\eval\human_eval\scores_*.csv   # RQ6
```
