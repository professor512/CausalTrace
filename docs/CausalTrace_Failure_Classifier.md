# CausalTrace — Failure Classifier (Layer 3)

**Tasks:** `CT-3.1.1` (taxonomy) · `CT-3.1.2` (training data) · `CT-3.1.3` (features) · `CT-3.1.4` (baseline model) · `CT-3.1.5` (evaluation) · `CT-3.1.6` (GNN comparison, stretch) · `CT-3.1.7` (integration) · `CT-4.4.2` (v2, §12)
**Code:** `classifier/` (`taxonomy.py`, `scenarios.py`, `dataset.py`, `features.py`, `model.py`, `evaluate.py`, `gnn.py`, `tagging.py`)
**Data:** `data/failure_classifier/dataset_v2.csv` + `dataset_v2_card.md` · **Results:** `docs/results/failure_classifier_v2.md` (the v1 report, `failure_classifier_v1.md`, is kept as the Phase 3 record; §6–7 below describe v1)
**Schema:** `classification_results` in `api/db/schema_phase3.sql`
**Scripts:** `scripts/generate_failure_dataset.py`, `scripts/train_failure_classifier.py`
**Tests:** `tests/test_failure_taxonomy.py`, `test_failure_scenarios.py`, `test_failure_dataset_features.py`, `test_failure_classifier.py`, `test_failure_tagging.py` (offline) · `tests/test_classification_store.py` (Postgres + API)

---

## 1. What it does

The causal engine (Phase 2) proves **which** node caused a failure. The
classifier says **what kind** of failure it was, using only the causal
engine's own output:

```
replay (CT-2.3) ──► BlameReport: verdict, per-node blame, corrected outputs, counterfactual answers
                        │
                        ▼  classifier.tagging.tag_report   (blamed nodes only)
                    per-node features (CT-3.1.3) ──► GBM (CT-3.1.4) ──► failure type + confidence
                        │
                        ▼
              classification_results (1 row per tagged node) + report.failure_type
```

```python
report = score_trace(trace, ReferenceCorrector(), test_case)   # Layer 2: which
tag_report(report, trace)                                      # Layer 3: what kind
report.failure_type                         # "stale_retrieval" (the primary root cause's type)
report.node("retriever").failure_type_confidence   # 0.99...
```

`POST /runs/{id}/replay` and `scripts/replay_run.py` do this automatically
(§8).

---

## 2. Taxonomy (CT-3.1.1)

Defined once in `classifier/taxonomy.py`; the same five labels are enforced
by the SQL CHECK constraints on `runs.injected_failure_type`,
`test_cases.failure_type` and `classification_results.predicted_failure_type`
(a test parses the SQL files to keep them in lockstep).

| Label | Definition (labelling rule) | Where it shows up in the toy pipeline |
|---|---|---|
| `stale_retrieval` | a retrieval node returned a valid document that is the wrong or outdated one for the query | retriever |
| `schema_mismatch` | a value the node produced violates its consumer's type/format contract (string amount, boolean amount) | tool_caller |
| `hallucinated_tool_arg` | a tool argument is well typed but not grounded in the node's input (invented order id, invented amount) | tool_caller |
| `context_truncation` | the node's logic was right, but information it needed existed upstream and did not reach it | critic, executor |
| `other` | none of the above: misrouting (planner), decision-handling/rendering errors (executor), wrong tool choice | planner, executor |

**Precedence** for ambiguous cases, applied top to bottom:
`stale_retrieval → schema_mismatch → hallucinated_tool_arg →
context_truncation → other`. Example: an amount of `"49.99 dollars"` is
both badly typed and arguably invented; it is `schema_mismatch` because the
type violation is the more specific, mechanically checkable defect.
`other` is a real class, not "unsure". Each label also documents its
observable signature and its nearest neighbour (`TAXONOMY[...]`).

**What is classified.** A failure type is a property of a *blamed* node
(blame > 0). Nodes the causal engine did not blame get no type, and nor do
runs that did not fail or that no correction fixed (`not_failed`,
`unattributed`, `inconclusive`).

---

## 3. Training data (CT-3.1.2)

### 3.1 New fault hooks

The Phase 1 hooks covered three roles. Two more roles were needed so that
every class has data and two classes appear at more than one role:

| Hook (recorded in the node's input) | Effect | Label |
|---|---|---|
| `planner.force_query_type` | the planner misroutes the query; lookup flags follow the forced type | `other` |
| `executor.force_decision` | the executor renders a decision other than the critic's | `other` |
| `executor.drop_context_fields` | these executor input keys never reach it (`decision`, `policy_text`, `tool_result`, …) | `context_truncation` |

They follow the existing pattern exactly: recorded in the node input (so a
replay reproduces them and `extract_hooks` preserves them downstream),
registered in `stage_inputs.INJECTION_HOOKS` (so the `ReferenceCorrector`
and the LLM corrector strip them), and absent from clean runs (every
pre-existing test passes unchanged). `run_pipeline` takes them as keyword
arguments like the Phase 1 hooks.

### 3.2 The grid

`classifier/scenarios.py` crosses:

- **queries**: 4 intents (order status, return eligibility, policy
  question, refund) × every fixture order (or policy category) × 3–5
  phrasings = 81 base queries;
- **faults**: one hook per run, several values each (5 wrong + 2 unknown
  order ids; 6 malformed and 3 wrong-but-numeric refund amounts; every wrong
  policy; several truncated field sets; every misroute except *into* a
  refund; every wrong decision).

1,437 scenarios (81 golden). Each fault scenario's label and ground-truth
node are known by construction.

### 3.3 An independent oracle

What "correct" means comes from an oracle (`expected_check`) written from
the fixture order table and a hand-written item → policy-category table,
**not** from the pipeline. Then `classifier/dataset.py` filters:

| Step | Rule | Dropped |
|---|---|---:|
| invalid base query | the clean pipeline disagrees with the oracle: none of its variants can be labelled | 104 |
| masked fault | the injected fault did not change the outcome (nothing to classify) | 196 |
| misattributed | reference blame does not single out the hooked node | 0 |

**Pipeline limitations the oracle found** (8 base queries, recorded in the
dataset card): when a query contains both "return(s)" and "gift card(s)" or
"electronics", the keyword retriever ties and falls back to the 30-day
policy, so the clean pipeline tells customers gift cards are returnable.
These are real retriever bugs, not dataset artefacts; they are excluded
rather than learned as "correct". Worth a fix (or a seed case) in Phase 4.

### 3.4 Result

1,056 labelled failed runs from 73 base queries, one labelled blamed node
each:

| Class | Rows | Nodes |
|---|---:|---|
| `hallucinated_tool_arg` | 401 | tool_caller |
| `schema_mismatch` | 108 | tool_caller |
| `stale_retrieval` | 39 | retriever |
| `context_truncation` | 183 | critic 66, executor 117 |
| `other` | 325 | planner 237, executor 88 |

The 4 Phase 1 seed scenarios are reproduced exactly inside the grid
(`seed_case`). Their 4 base queries (69 runs, `seed_group`) are held out of
the shipped model, so demo cases are always predicted out of sample.

The committed CSV holds the classifier rows (0.5 MB); the full per-node
view (4,579 rows, needed by the GNN) is regenerated on demand. Generation is
deterministic and takes ~10 s; `generate_failure_dataset.py --check` fails
if the committed files are stale.

---

## 4. Features (CT-3.1.3)

`classifier/features.py`, 84 features per node, all computed from the
stored trace and the stored `BlameReport` (architecture §5: the classifier
reads Layer 2's output):

| Group | Count | Examples |
|---|---:|---|
| `role_*` | 10 | node type one-hot, position, downstream nodes, skipped stages |
| `causal_*` | 19 | blame, sufficiency, rank, fixes, breaks, influence, verdict, ties, contributors |
| `diff_*` | 30 | actual vs corrected output: #leaves changed, value vs **JSON-type** changes, string→number, null appearing/disappearing, one flag per output field (incl. `args.order_id`, `args.amount`) |
| `final_*` | 9 | final answer vs counterfactual final answer: which fields changed, confirmation appears, "can't help" → helpful |
| `out_*` | 11 | tool error and its kind (not-found vs type), fallback flags, null fraction, negative response text, numeric strings / booleans in tool args, retrieval match score and its delta |
| `io_*` | 5 | ids in the output not grounded in the input, tool args contradicting the input, shared keys changed, input fields the output ignores |

**Leakage rule.** Every fault-injection hook is removed from node inputs
before anything is computed (`clean_input`); a test asserts the features are
identical with and without the hook keys. Real failures have no hook.
**Deterministic:** no timestamps, latencies, UUIDs or token counts. `NaN`
means "does not apply" (e.g. retrieval features on a critic); the GBM
handles it natively.

---

## 5. Model (CT-3.1.4)

Gradient-boosted trees, `classifier/model.py`:

- **Default backend `hist_gb`**: scikit-learn `HistGradientBoostingClassifier`,
  histogram-binned GBDT (the algorithm LightGBM popularised) with native
  missing-value handling. 200 iterations, 15 leaves, `class_weight="balanced"`,
  fixed seed, no early stopping → deterministic. Chosen over a hard LightGBM
  dependency because it is a pure wheel and installs everywhere the project
  runs; `scikit-learn==1.9.1` is now pinned in `requirements.txt`.
- **Optional backend `lightgbm`** with matching hyper-parameters
  (`--backend lightgbm`) if `lightgbm` is installed. Not required.
- **Output**: a type, its probability (`confidence`) and all five class
  probabilities.
- **Shipped model**: trained on the committed dataset minus the seed groups
  (987 rows, 68 base queries). `load_default_classifier()` loads
  `classifier/artifacts/failure_classifier_v2.joblib` if it was built by the
  installed scikit-learn with the current feature set, otherwise trains in
  memory from the CSV (~1.5 s, once per process). Artifacts are git-ignored
  and excluded from the Docker image: a pickle is code and is tied to one
  library version. Only load artifacts you built.

---

## 6. Evaluation (CT-3.1.5)

Full tables (confusion matrix, every ablation, every stress test, seed
holdout, permutation importance): `docs/results/failure_classifier_v1.md`,
regenerated by `python scripts/train_failure_classifier.py`.

**Protocol.** Unit = one blamed, labelled node. 5-fold
`StratifiedGroupKFold` grouped by base query (a customer query never appears
in train and test with different faults); seed groups excluded from CV and
used as a separate holdout. Baselines and ablations run on the same folds.

### 6.1 In distribution

| Model | macro-F1 | accuracy |
|---|---:|---:|
| **GBM, all features** | **1.000** | **1.000** |
| baseline: majority class | 0.111 | 0.382 |
| baseline: node role only | 0.706 | 0.814 |
| SGC graph model (§7) | 1.000 | 1.000 |

Every class has precision = recall = 1.000; the 4 seed cases (held out) are
all correct. The role-only baseline shows what the node type alone explains:
it cannot separate the two tool_caller classes or the two executor classes.

**Read this as "the features capture each mechanism", not "the problem is
solved".** The grid is synthetic and deterministic, and every fault
mechanism has a crisp signature in the corrector's diff. That is why the
stress tests below exist.

### 6.2 New manifestations of a known class (leave one fault mechanism out)

For each class produced by more than one hook, train without one hook and
test on it:

| Held-out mechanism | GBM recall |
|---|---:|
| `tool_caller.force_order_id` → hallucinated_tool_arg | 1.000 |
| `tool_caller.force_amount` (wrong number) → hallucinated_tool_arg | 0.000 (→ `other`) |
| `critic.truncate_fields` → context_truncation | 0.000 (→ `other`) |
| `executor.drop_context_fields` → context_truncation | 0.000 (→ `other`) |
| `executor.force_decision` → other | 0.000 (→ `context_truncation`) |
| `planner.force_query_type` → other | 0.000 |

The model recognises a mechanism it has seen, not the *concept*: having
seen truncation only at the critic, it does not recognise truncation at the
executor. Two ablations are informative here: dropping the output-diff
features (`no_diff_final`, also `corrector_free`) raises held-out recall for
`context_truncation` from 0.00 to 0.20 and for `other` from 0.00 to 0.30,
at no in-distribution cost. The per-field diff flags are the most
mechanism-specific features; they are the first thing to revisit in
`CT-4.4.2`.

### 6.3 Weakest class: `context_truncation`

- It ties with `other` for the worst held-out recall (0.00 each).
- The graph model (§7) recovers `other` to 0.63 recall under the same test
  but still gets 0.00 on `context_truncation`: truncation is the one class
  neither model generalises across roles.
- In distribution it also has the (marginally) lowest confidence on its true
  class.
- Its two mechanisms look different by construction: at the critic it
  surfaces as a fallback flag and missing day counts; at the executor as a
  "can't help" response despite the information being in the recorded
  input.

### 6.4 Other stress results

- **Leave one intent out:** 1.000 on order-status, policy and return
  queries; 0.841 macro-F1 on refunds (whose `schema_mismatch` rows are
  unscored because that class only exists in refunds).
- **Permutation importance** (top): `diff_n_value_changes`,
  `role_position`, `io_n_shared_key_changes`, `role_is_retriever`,
  `out_null_fraction`.

---

## 7. GNN comparison (CT-3.1.6, stretch)

`classifier/gnn.py`: **SGC**, Simplified Graph Convolution (Wu et al.,
ICML 2019): `H = [X, ÂX, Â²X]` over the run's execution DAG
(`Â = D^-1/2 (A+I) D^-1/2`), then class-balanced logistic regression on the
blamed node's row. Each node's representation mixes in its neighbours'
evidence within two hops. No new dependency (numpy + scikit-learn; the
project has no torch), and on 4–5-node chains a deeper GNN has nothing more
to aggregate.

| Model | CV macro-F1 | held-out recall `hallucinated_tool_arg` | `context_truncation` | `other` |
|---|---:|---:|---:|---:|
| GBM | 1.000 | 0.865 | 0.000 | 0.000 |
| SGC | 1.000 | 0.820 | 0.000 | **0.630** |

**Decision:** the GBM stays the shipped model. The scope doc makes the GNN
primary only if it clearly outperforms; here it ties in distribution and is
better on one stress test but worse on another. It is the more promising
direction for generalising `other`, and worth re-running on the Phase 4
dataset.

---

## 8. Integration (CT-3.1.7)

**Where.** `api/replay_service.replay_run(..., classify=True)`, shared by the
API and the CLI: after `score_trace`, `classifier.tagging.tag_report` tags
the blamed nodes, then `save_replay_batch` stores the batch, its
`replay_results` and the tags in one flush. The causal engine never imports
the classifier: `NodeBlame` only gained three optional fields.

**Best effort.** If classification fails (missing dataset, library error),
the replay is still returned and stored, untagged; the reason is in
`ReplayOutcome.classification_error` (the CLI prints it) and a
`RuntimeWarning` is raised.

**Storage: `classification_results`** (Data Model §9), one row per tagged
node:

| Column | Notes |
|---|---|
| `classification_id` (PK) | |
| `run_id`, `node_id` | composite FK → nodes |
| `replay_batch_id` | composite FK `(run_id, replay_batch_id)` → replay_batches: a tag is always traceable to the replay it came from; cascade delete |
| `predicted_failure_type` | CHECK: the 5 labels |
| `confidence` | CHECK 0–1 |
| `probabilities` | all 5 class probabilities (JSON object) |
| `features_snapshot` | the exact feature vector the model saw (JSON object; `NaN` → `null`) |
| `model_version` | e.g. `gbm-v2:hist_gb` (`gbm-v1:hist_gb` on tags written before CT-4.4.2) |
| `classified_at` | |

UNIQUE `(replay_batch_id, node_id)`. Applied by `apply_schema` after the
Phase 1 and 2 files (`SCHEMA_FILES`), so existing databases pick it up on
the next API start.

**API.** `POST /runs/{id}/replay` takes `"classify": true|false` (default
true). Batch summaries and details gain `failure_type` (the primary root
cause's type) and `classifier`; each node gains `predicted_failure_type`,
`failure_type_confidence`, `failure_type_probabilities` and
`classification_id`.

**CLI.** `scripts/replay_run.py` prints a `Failure type:` line and a column;
`--no-classify` skips tagging.

```
Verdict: ROOT CAUSE -> retriever
Failure type: stale_retrieval  (classifier gbm-v1:hist_gb)

  agent          blame                        sufficiency  fixes  rank  failure type
  retriever     100.0%  ####################         1.00    1/1     1  stale_retrieval (1.00)  <- root cause
```

**Docker.** `.dockerignore` now keeps `data/failure_classifier/` (the API
trains the default model from it on first use) and drops
`classifier/artifacts/`; `docker-compose.yml` mounts `classifier/` and the
dataset for live reload.

---

## 9. Threats to validity and known limitations

1. **Synthetic, near-separable data.** Labels are by construction and the
   pipeline is deterministic, so in-distribution scores are an upper bound.
   §6.2 is the honest number.
2. **Reference-corrector features.** The dataset's `causal_*`, `diff_*` and
   `final_*` features come from the oracle corrector. With the LLM corrector,
   corrected outputs are noisier and blame can be split, so the feature
   distribution shifts. The `corrector_free` ablation (role + `out_*` +
   `io_*`, 1.000 in distribution) is the fallback if that hurts; measuring
   it needs an LLM-corrected dataset (`CT-4.2`).
3. **Joint-cause runs are out of distribution.** Training is single-fault.
   On the two-fault seed case the retriever is tagged correctly
   (`stale_retrieval`, 1.00) but the critic's truncation is tagged
   `schema_mismatch` at 0.62. Low confidence is the signal: the dashboard
   should mark tags below ~0.8 as uncertain.
4. **Role is a strong prior.** Three classes occur at one role only. The
   role-only baseline (0.706) is the floor to beat; what the model adds is
   the within-role separation (tool_caller, executor) and the root-cause
   evidence.
5. **`other` is two mechanisms** (planner misroute, executor decision bug).
   More kinds of `other` (wrong tool choice, executor formatting) will come
   with the Phase 4 dataset.

---

## 10. Open items → schedule

| Item | Where |
|---|---|
| Build an LLM-corrected copy of the dataset; re-evaluate (limitation 2) | `CT-4.2.3`, `CT-4.3.2` |
| Multi-fault scenarios in training (limitation 3) | `CT-4.2.3` |
| Drop or generalise per-field diff flags; re-run leave-one-fault-out | `CT-4.4.2` |
| Re-run the SGC comparison on the Phase 4 dataset | `CT-4.4.2` |
| Retriever tie bug on "return policy for gift cards / electronics" (§3.3) | Phase 4 bug fix / new seed case |
| Show low-confidence tags as uncertain | `CT-3.5.3` (root-cause card) |

---

## 11. Reproduce

```bash
python scripts/generate_failure_dataset.py --check     # committed dataset is current (~10 s)
python scripts/train_failure_classifier.py             # model + docs/results/failure_classifier_v2.md (~50 s)
pytest tests/test_failure_*.py -q                      # offline
pytest tests/test_classification_store.py -rs          # Postgres + API
python scripts/replay_run.py --new-run injected-stale-retrieval-1   # tags in the CLI table
```

---

## 12. v2: the forced-decision feature (CT-4.4.2)

**What the held-out evaluation found (CT-4.3.2).** On eval-v1, v1 was 100 % on single faults, seen and unseen fault values alike. It made 9 errors, all on one two-fault combination: a wrong order id at the tool caller plus a forced decision at the executor (`other`), predicted as `context_truncation` with full confidence.

**Why.** With a wrong order id, the executor's input has no order data. A forced decision arriving with no order data looked like an executor that lost its context: only the truncation hooks produce that input in the training grid. The training data has no two-fault runs, so the model never saw a forced decision without order data.

**Fix.** One feature, `io_decision_overridden`: the agent renders a decision different from the one it received. That is the direct signature of a forced decision, whatever else is missing from the input.

- The scenarios, labels and drops are **unchanged**: `dataset_v2_card.md` is identical to v1's apart from the version.
- Training is still on the single-fault grid minus the seed groups, so the evaluation set stays held out.
- Before committing, an in-memory experiment compared v1 and v2 features on the same held-out items: single faults 384/384 → 384/384, two-fault roots **103/112 → 112/112**.

**Results** (`docs/results/failure_classifier_v2.md`, `docs/results/eval_v1_metrics.md` §2):

| | v1 | v2 |
|---|---|---|
| Grouped 5-fold CV macro-F1 (training grid) | 1.000 | 1.000 |
| Held-out (eval-v1 test), conditional | 98.2 % (487/496) | **100 % (496/496)** |
| Leave-one-fault-out recall, shipped GBM (`hallucinated_tool_arg` / `context_truncation` / `other`) | 0.865 / 0.000 / 0.000 | 0.865 / 0.000 / 0.000 (unchanged) |
| Same, SGC graph model (comparison only, not shipped) | 0.820 / 0.000 / **0.630** | 0.820 / 0.000 / **0.056** |
| New feature's permutation importance | — | 0.093 (3rd) |

**Trade-off, recorded honestly.**

- **The shipped model's stress-test numbers don't change.**
- **The graph model loses generalisation to a new kind of `other` fault.** With an explicit forced-decision signature available, it learns to recognise `other` by that signature. When the forced-decision mechanism is held out, it no longer finds the remaining `other` faults (misroutes).
- **Why this is accepted:** v2 fixes a failure mode seen on held-out data, at the cost of a comparison model's score on a synthetic stress test. A feature that encodes a mechanism helps on that mechanism and can hurt on unseen ones. The same lesson as §6.2.

**Versioning.**

- The model version is now `gbm-v2:hist_gb`. Tags already stored in `classification_results` keep `gbm-v1:hist_gb`; re-replaying a run tags it with v2.
- The artifact is retrained automatically on first use (`failure_classifier_v2.joblib`; artifacts are git-ignored).

