# CausalTrace — Explanation Generator (Layer 4)

**Tasks:** `CT-3.2.1` (prompt over causal-test output only) · `CT-3.2.2` (LLM generator) · `CT-3.2.3` (guardrails) · `CT-3.2.4` (human eval) · `CT-3.2.5` (`POST /runs/{id}/explain`)
**Code:** `explain/` (`facts.py`, `prompt.py`, `guardrails.py`, `generator.py`, `format.py`) · `api/explain_service.py` · `api/db/explanation_store.py`
**Schema:** `explanations` in `api/db/schema_phase3.sql`
**Scripts:** `scripts/explain_run.py` (CLI), `scripts/explanation_eval.py` (human-eval kit)
**Tests:** `tests/test_explain_guardrails.py`, `tests/test_explain_generator.py` (offline) · `tests/test_explanation_store.py` (Postgres + API)

---

## 1. What it does

```
replay batch (CT-2.4) + failure-type tags (CT-3.1.7)
        │
        ▼  explain.facts.build_facts        whitelist → fact sheet {fact id: value}
   fact sheet  ── the generator's ONLY input
        │
        ▼  explain.prompt.build_prompt      facts + rules + JSON reply contract
   LLM (EXPLANATION_MODEL)  ──►  {"sentences": [{"text", "fields": [fact ids]}]}
        │
        ▼  explain.guardrails.check_claims  citations, numbers, agents, types, causality, content
   pass → store          fail → retry with violations (×3) → template fallback
        │
        ▼
   explanations row (text, per-sentence citations, facts, guardrail outcome)
```

Example (stale-retrieval seed case, template generator):

> The final answer was wrong, and the causal test identifies the retriever as
> the root cause. Correcting only the retriever's output made the final answer
> correct in 1 of 1 replay trials, so it carries 100% of the blame. The
> classifier labels the retriever's failure as stale or wrong retrieval (100%
> confidence), meaning a valid but wrong or outdated document was retrieved for
> the query. Correcting any other agent alone left the answer wrong: the
> planner, the tool caller, the critic and the executor each have 0% blame.

Each sentence is stored with the fact ids it cites, e.g. sentence 2 →
`nodes.retriever.outcome_after_intervention`, `nodes.retriever.fixes`,
`nodes.retriever.valid_trials`, `nodes.retriever.blame`.

---

## 2. Input: the fact sheet (CT-3.2.1)

Architecture §6 says the generator sees only causal-test outputs, never raw
logs. That is enforced by a **whitelist in code** (`explain/facts.py`), not by
prompt wording.

| Fact ids | From | Meaning |
|---|---|---|
| `original_correct` | report | the **before** outcome |
| `verdict`, `primary_root_cause`, `root_causes`, `contributors`, `tie`, `tie_break` | report | what the causal test established |
| `corrector`, `trials_per_node` | report | how the test was run |
| `failure_type` | classifier (CT-3.1.7) | the primary root cause's type |
| `agents_tested`, `n_agents_tested` | report | which agents ran |
| `nodes.<role>.blame / rank / fixes / valid_trials / sufficiency / breaks / changed` | report | per-agent blame evidence |
| `nodes.<role>.outcome_after_intervention` | report | the **after** outcome when only that agent is corrected |
| `nodes.<role>.correction_failed` | report | the corrector failed for it |
| `nodes.<role>.predicted_failure_type / failure_type_confidence` | classifier | per-agent type |
| `joint.fixed / repaired / necessary / leave_one_out.<role> / changed_fields.<role>` | report | multi-fault joint test (field *names* only) |
| `taxonomy.<type>` | `explain/facts.py` | one-line meaning of each predicted type |

**Never in the fact sheet** (and tested): the query, any agent input or
output, `corrected_output`, `replayed_final_output`, `errors`, node/run ids,
and `test_case_name` (a name like `injected-stale-retrieval-1` would hand the
model the label). Null facts are dropped, except `primary_root_cause`
(the explanation must be able to say there is none).

The `taxonomy.*` meanings are written without digits or agent names. The
classifier's longer definitions contain examples like "30-day policy",
which the guardrails would rightly reject if repeated.

**Prompt** (`explain/prompt.py`, `PROMPT_VERSION = "explain-v1"`): the
pipeline's agent order, what a counterfactual test is, every fact as
`id = value (meaning)`, what to write (2–4 sentences: verdict + root cause,
evidence, failure type, optionally other agents), the rules the checker
enforces, and the JSON reply shape. `PROMPT_VERSION` is stored with every
explanation; bump it whenever the template or whitelist changes.

---

## 3. Generators (CT-3.2.2)

| | `llm` (default) | `template` |
|---|---|---|
| Model | `EXPLANATION_MODEL` = `gemini-3.6-flash` (CT-0.2.8 explanation tier), JSON mode | none |
| Needs | `GEMINI_API_KEY` | nothing |
| Output | model-written sentences, each citing fact ids | fixed sentences per verdict shape (root cause, tie, joint cause, unattributed, inconclusive, not failed), filled from the facts |
| Grounding | checked by the guardrails, retried | tested: passes the guardrails for every seed case, every fault mechanism and every verdict shape |

`LLMExplainer` behaviour:

- **Retries:** up to `max_attempts` (3), each time feeding the violations
  back in the prompt.
- **Temporary provider errors** don't use up an attempt: a 429 waits for
  the server's retry hint, and a 503 ("model experiencing high demand")
  backs off 5 → 10 → 20 → 40 → 60 s. Both are capped at 5 waits per
  explanation.
- **Fallback:** if every attempt fails, it returns the **template**
  explanation with `guardrail.fallback_reason` set, keeping the rejected
  attempts' violations and token usage. The reason says whether the model
  was unavailable or its replies failed the guardrails. `fallback=False`
  raises instead.

**It never returns an explanation that failed the guardrails.**

---

## 4. Guardrails (CT-3.2.3)

`explain/guardrails.py`. Every sentence must cite ≥ 1 fact id, and:

| # | Check | Rejects, e.g. |
|---|---|---|
| 1 | structure: 1–6 sentences, ≤ 300 chars | an essay |
| 2 | every cited id is in this run's fact sheet | `nodes.retriever.query` |
| 3 | every number equals a cited numeric fact (as given, 2 dp, % of a 0–1 value, or a cited list's length) | "82% of the blame", "the 14-day policy" |
| 4 | every agent named is one a cited fact is about | "after the planner misrouted it" with no planner fact |
| 5 | every failure type named is the value of a cited *predicted-type* fact (citing only its meaning isn't enough) | "a schema mismatch" on a stale-retrieval run |
| 6 | a positive causal claim ("root cause", "caused", "responsible", …) names only agents with blame > 0, and none if the verdict established no root cause (negated sentences are exempt) | "the critic also caused it" (blame 0) |
| 7 | text in double quotes / backticks is a cited fact value or id | `"standard_30_day"` |
| 8 | no words about the run's *data* (`DOMAIN_TERMS`: policy, order, refund, customer, days, …) unless a cited fact contains them; the model never saw the trace | "returned the general policy instead of the electronics one" |
| 9 | coverage: names every root cause, or cites `verdict` when there is none | an explanation that only discusses blameless agents |

A **red-team table** in `tests/test_explain_guardrails.py` checks that each
of the fabrications in that column is rejected for its specific reason, and
that a faithful explanation passes.

**What the checks cannot catch:** an invented *mechanism* phrased in
general words ("because it ignored its context"). The prompt forbids "why"
speculation; the human-eval pass (§5) is what measures whether that holds.
The checks are deliberately conservative: a harmless sentence that trips one
is still rejected, and the cost is a retry or the template.

`DOMAIN_TERMS` is the toy pipeline's vocabulary; instrumenting another
pipeline means extending it.

---

## 5. Human eval (CT-3.2.4)

`scripts/explanation_eval.py` produces the review sheet for **15 runs**
covering every verdict shape and all 5 agents:

| Items | Verdict | Source |
|---|---|---|
| E01–E04 | root_cause | the 4 seed failure cases |
| E05 | joint_cause | multi-fault seed case |
| E06 | unattributed | same case, joint fallback off |
| E07 | not_failed | golden case |
| E08–E15 | root_cause | one generated scenario per fault mechanism (planner misroute, executor decision, executor/critic truncation, wrong and malformed refund amounts, unknown order id, wrong policy) |

```bash
python scripts/explanation_eval.py            # LLM (needs GEMINI_API_KEY); --rpm 10 to pace
# read docs/results/explanation_eval_v1_llm.md; fill in explanation_eval_v1_llm.csv:
#   supported (y/n), unsupported_claims, clarity (1-5), reviewer, notes
python scripts/explanation_eval.py --summarize docs/results/explanation_eval_v1_llm.csv
```

**Rule for reviewers:** judge each explanation against *its own cited
facts*, which the sheet prints with values. Mark `supported = n` if any
claim isn't established by them: an agent, number, type or cause that isn't
there, or anything about the run's data. The injected label is shown for
context only.

**Status:** the kit and a template-generator baseline
(`docs/results/explanation_eval_v1_template.{md,csv}`) are committed. **The
human pass on LLM output has not been done yet**: it needs a Gemini key and
a person, and is open in the schedule. Record its summary here when done:

> *(pending: paste the `--summarize` output)*

---

## 6. API, storage, CLI (CT-3.2.5)

**`POST /runs/{run_id}/explain`** → 201 `ExplanationOut`

```json
{"replay_batch_id": null, "generator": "llm"}
```

Both fields are optional: the default batch is the run's newest, and the
generator is `llm` or `template`.

| Status | When |
|---|---|
| 201 | explanation generated and stored |
| 404 | unknown run, or `replay_batch_id` not a batch of this run |
| 409 | the run has never been replayed (`POST /runs/{id}/replay` first) |
| 422 | bad body |
| 503 | `generator: llm` without `GEMINI_API_KEY` |

Also `GET /runs/{run_id}/explanations` (newest first, paginated) and
`GET /runs/{run_id}/explanations/{explanation_id}`.

`ExplanationOut` contains:

- `text`, `claims` (each `{text, fields}`) and `referenced_fields`;
- `facts`: the exact fact sheet the generator was given;
- `generator`, `model_used`, `prompt_version`;
- `guardrail` (`passed`, `attempts`, `violations` of rejected attempts, `fallback_reason`);
- `token_usage`, `flagged_unsupported`, `created_by`, `generated_at`.

**`explanations` table** (Data Model §10), one row per explanation:

- **Linked to the replay batch**, via the composite FK
  `(run_id, replay_batch_id)` → `replay_batches`, with cascade delete.
- **Deliberately no FK to nodes or raw trace data** (§10 design note).
- **Columns beyond §10:** `claims`, `facts`, `generator`, `prompt_version`,
  `guardrail`, `token_usage`, `created_by`.
- **CHECKs:** `generator` must be `llm` or `template`, `text` must be
  non-empty, and the JSON columns must have the right shapes.
- `flagged_unsupported` defaults to false, for the human-eval pass.

**CLI**

```bash
python scripts/explain_run.py <run_id> [--generator template] [--batch ID] [--no-save] [--json]
python scripts/explain_run.py --show <run_id>
python scripts/explain_run.py --case injected-stale-retrieval-1 --generator template   # offline, no DB
```

---

## 7. Limitations

1. **Mechanism hallucination** isn't mechanically detectable (§4); the
   human eval measures it.
2. **Explanations are only as good as the causal test.** On a joint-cause
   run, the explanation faithfully repeats the classifier's low-confidence
   critic tag (`schema_mismatch`, 62%; see
   `CausalTrace_Failure_Classifier.md` §9). The confidence is stated, which
   is the right behaviour, but a reader may still over-trust it.
3. **Fact-level, not trace-level.** By design the explanation can't say *what*
   the retriever returned. That detail belongs to Screen 3 (agent drill-down,
   `CT-4.1`), which shows inputs and outputs directly.
4. **`DOMAIN_TERMS` is pipeline-specific** (§4).

---

## 8. Open items → schedule

| Item | Where |
|---|---|
| Human pass on LLM explanations; record the unsupported-claim rate in §5 | `CT-3.2.4` |
| Set `flagged_unsupported` from the reviewed CSV (needs a small update endpoint or script) | `CT-3.2.4` / `CT-4.3` |
| Show the explanation with its citations on the root-cause card | `CT-3.5.3` |
| Blind human-eval rubric for the paper | `CT-4.3.3` |
