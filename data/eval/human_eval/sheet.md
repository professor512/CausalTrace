# Explanation review sheet (blind)

For each entry, read the facts, then the explanation, and score it in your CSV (`scores_<your name>.csv`, from `scores_blank.csv`):

- **accuracy (1-5):** every statement is true of these facts.
- **groundedness (1-5):** every statement is backed by the facts; nothing about *why* beyond what they show.
- **clarity (1-5):** a developer understands, in one read, which agent failed and why.
- **unsupported_claims:** copy any claim the facts don't support, word for word.

Don't open `key.json` until everyone has scored.

---

## B01

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | planner |
| `root_causes` | ["planner"] |
| `contributors` | ["planner"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | other |
| `agents_tested` | ["planner", "retriever", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 1.0 |
| `nodes.planner.rank` | 1 |
| `nodes.planner.fixes` | 1 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 1.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | True |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.planner.predicted_failure_type` | other |
| `nodes.planner.failure_type_confidence` | 0.9999960756867761 |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | False |
| `nodes.retriever.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |

**Explanation:**

> The final answer was wrong, and the causal test identifies the planner as the root cause. Correcting only the planner's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the planner's failure as other (100% confidence), meaning a failure outside the four named types, such as misrouting a request or mishandling a decision. Correcting any other agent alone left the answer wrong: the retriever, the critic and the executor each have 0% blame.

---

## B02

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | executor |
| `root_causes` | ["executor"] |
| `contributors` | ["executor"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | context_truncation |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 1.0 |
| `nodes.executor.rank` | 1 |
| `nodes.executor.fixes` | 1 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 1.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | True |
| `nodes.executor.outcome_after_intervention` | True |
| `nodes.executor.correction_failed` | False |
| `nodes.executor.predicted_failure_type` | context_truncation |
| `nodes.executor.failure_type_confidence` | 0.9999956764796404 |
| `taxonomy.context_truncation` | information the agent needed existed upstream but did not reach it |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the executor as the root cause with a verdict of root_cause. When only the executor was corrected, the final answer became correct, resulting in a blame of 100% for this agent. The predicted failure type for the executor is context_truncation, which means information the agent needed existed upstream but did not reach it, with a confidence of 100%. The planner, tool caller, and critic each received 0% blame as their individual corrections did not fix the final answer.

---

## B03

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | planner |
| `root_causes` | ["planner"] |
| `contributors` | ["planner"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | other |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 1.0 |
| `nodes.planner.rank` | 1 |
| `nodes.planner.fixes` | 1 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 1.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | True |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.planner.predicted_failure_type` | other |
| `nodes.planner.failure_type_confidence` | 0.999998206908298 |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |

**Explanation:**

> The final answer was wrong, and the causal test identifies the planner as the root cause. Correcting only the planner's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the planner's failure as other (100% confidence), meaning a failure outside the four named types, such as misrouting a request or mishandling a decision. Correcting any other agent alone left the answer wrong: the tool caller, the critic and the executor each have 0% blame.

---

## B04

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | joint_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller", "executor"] |
| `contributors` | ["tool_caller", "executor"] |
| `tie` | True |
| `tie_break` | upstream_first |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | hallucinated_tool_arg |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.5 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | hallucinated_tool_arg |
| `nodes.tool_caller.failure_type_confidence` | 0.9999965019928788 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.5 |
| `nodes.executor.rank` | 2 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | True |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `nodes.executor.predicted_failure_type` | context_truncation |
| `nodes.executor.failure_type_confidence` | 0.9999956764796362 |
| `joint.fixed` | True |
| `joint.repaired` | ["tool_caller", "executor"] |
| `joint.necessary` | ["tool_caller", "executor"] |
| `joint.leave_one_out.tool_caller` | False |
| `joint.leave_one_out.executor` | False |
| `joint.changed_fields.tool_caller` | ["args", "error", "result"] |
| `joint.changed_fields.executor` | ["response_text"] |
| `taxonomy.context_truncation` | information the agent needed existed upstream but did not reach it |
| `taxonomy.hallucinated_tool_arg` | a tool was called with a well-typed argument that is not grounded in the agent's input |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test establishes a joint cause with the tool caller as the primary root cause and the executor also as a root cause. Correcting the tool caller or executor individually did not fix the final answer, but correcting the joint set of agents together made the final answer correct, with both the tool caller and the executor each receiving 50% blame. The tool caller's failure type was classified as hallucinated tool arg, meaning a tool was called with a well-typed argument that is not grounded in the agent's input, with a confidence of 100%. The planner and critic were tested and both received 0% blame.

---

## B05

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller"] |
| `contributors` | ["tool_caller"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | schema_mismatch |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 1.0 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 1 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 1.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | schema_mismatch |
| `nodes.tool_caller.failure_type_confidence` | 0.9999958233299188 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.schema_mismatch` | a value did not match the type or format its consumer expects |

**Explanation:**

> The final answer was wrong, and the causal test identifies the tool caller as the root cause. Correcting only the tool caller's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the tool caller's failure as schema mismatch (100% confidence), meaning a value did not match the type or format its consumer expects. Correcting any other agent alone left the answer wrong: the planner, the critic and the executor each have 0% blame.

---

## B06

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller"] |
| `contributors` | ["tool_caller"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | hallucinated_tool_arg |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 1.0 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 1 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 1.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | hallucinated_tool_arg |
| `nodes.tool_caller.failure_type_confidence` | 0.9999850561163247 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.hallucinated_tool_arg` | a tool was called with a well-typed argument that is not grounded in the agent's input |

**Explanation:**

> The final answer was wrong, and the causal test identifies the tool caller as the root cause. Correcting only the tool caller's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the tool caller's failure as hallucinated tool argument (100% confidence), meaning a tool was called with a well-typed argument that is not grounded in the agent's input. Correcting any other agent alone left the answer wrong: the planner, the critic and the executor each have 0% blame.

---

## B07

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | planner |
| `root_causes` | ["planner"] |
| `contributors` | ["planner"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | other |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 1.0 |
| `nodes.planner.rank` | 1 |
| `nodes.planner.fixes` | 1 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 1.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | True |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.planner.predicted_failure_type` | other |
| `nodes.planner.failure_type_confidence` | 0.999998206908298 |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the planner as the root cause. When only the planner was corrected, the final answer became correct, resulting in a blame of 100%. The failure type was predicted as other, which means a failure outside the four named types, such as misrouting a request or mishandling a decision, with a confidence of 100%. The tool caller, critic, and executor each received a blame of 0%.

---

## B08

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | executor |
| `root_causes` | ["executor"] |
| `contributors` | ["executor"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | context_truncation |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 1.0 |
| `nodes.executor.rank` | 1 |
| `nodes.executor.fixes` | 1 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 1.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | True |
| `nodes.executor.outcome_after_intervention` | True |
| `nodes.executor.correction_failed` | False |
| `nodes.executor.predicted_failure_type` | context_truncation |
| `nodes.executor.failure_type_confidence` | 0.9999956764796404 |
| `taxonomy.context_truncation` | information the agent needed existed upstream but did not reach it |

**Explanation:**

> The final answer was wrong, and the causal test identifies the executor as the root cause. Correcting only the executor's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the executor's failure as context truncation (100% confidence), meaning information the agent needed existed upstream but did not reach it. Correcting any other agent alone left the answer wrong: the planner, the tool caller and the critic each have 0% blame.

---

## B09

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | retriever |
| `root_causes` | ["retriever"] |
| `contributors` | ["retriever"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | stale_retrieval |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 1.0 |
| `nodes.retriever.rank` | 1 |
| `nodes.retriever.fixes` | 1 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 1.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | True |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.retriever.predicted_failure_type` | stale_retrieval |
| `nodes.retriever.failure_type_confidence` | 0.9999966709538511 |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.stale_retrieval` | a valid but wrong or outdated document was retrieved for the query |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the retriever as the root cause. When the retriever alone was corrected, the final answer became correct, resulting in a blame of 100%. The predicted failure type is stale_retrieval, which means a valid but wrong or outdated document was retrieved for the query, with a confidence of 100%. The planner, tool caller, critic, and executor each received 0% blame as correcting them did not fix the final answer.

---

## B10

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | joint_cause |
| `primary_root_cause` | retriever |
| `root_causes` | ["retriever", "executor"] |
| `contributors` | ["retriever", "executor"] |
| `tie` | True |
| `tie_break` | upstream_first |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | stale_retrieval |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.5 |
| `nodes.retriever.rank` | 1 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | True |
| `nodes.retriever.outcome_after_intervention` | False |
| `nodes.retriever.correction_failed` | False |
| `nodes.retriever.predicted_failure_type` | stale_retrieval |
| `nodes.retriever.failure_type_confidence` | 0.9999966709538511 |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.5 |
| `nodes.executor.rank` | 2 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | True |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `nodes.executor.predicted_failure_type` | other |
| `nodes.executor.failure_type_confidence` | 0.9999902883913704 |
| `joint.fixed` | True |
| `joint.repaired` | ["retriever", "executor"] |
| `joint.necessary` | ["retriever", "executor"] |
| `joint.leave_one_out.retriever` | False |
| `joint.leave_one_out.executor` | False |
| `joint.changed_fields.retriever` | ["category", "match_score", "matched_keywords", "policy_id", "policy_text"] |
| `joint.changed_fields.executor` | ["decision", "response_text"] |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |
| `taxonomy.stale_retrieval` | a valid but wrong or outdated document was retrieved for the query |

**Explanation:**

> The final answer was wrong and no single correction fixed it; the causal test attributes the failure jointly to the retriever and the executor. Correcting them together made the answer correct and leaving any one of them uncorrected kept it wrong, so the blame is split: the retriever 50% and the executor 50%. The classifier labels the retriever's failure as stale or wrong retrieval (100% confidence), meaning a valid but wrong or outdated document was retrieved for the query. The classifier labels the executor's failure as other (100% confidence), meaning a failure outside the four named types, such as misrouting a request or mishandling a decision. Correcting any other agent alone left the answer wrong: the planner, the tool caller and the critic each have 0% blame.

---

## B11

| Fact | Value |
|---|---|
| `original_correct` | True |
| `verdict` | not_failed |
| `primary_root_cause` | null |
| `root_causes` | [] |
| `contributors` | [] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | True |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | True |
| `nodes.executor.correction_failed` | False |

**Explanation:**

> The pipeline's final answer was already correct, so there is no failure to explain.

---

## B12

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | planner |
| `root_causes` | ["planner"] |
| `contributors` | ["planner"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | other |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 1.0 |
| `nodes.planner.rank` | 1 |
| `nodes.planner.fixes` | 1 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 1.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | True |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.planner.predicted_failure_type` | other |
| `nodes.planner.failure_type_confidence` | 0.9999982069082967 |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | False |
| `nodes.retriever.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the planner as the root cause. When only the planner was corrected, the final answer became correct, resulting in a blame of 100% for this agent. The predicted failure type is other, which means a failure outside the four named types, such as misrouting a request or mishandling a decision, with a confidence of 100%. The retriever, tool caller, critic, and executor all received zero blame.

---

## B13

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | planner |
| `root_causes` | ["planner"] |
| `contributors` | ["planner"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | other |
| `agents_tested` | ["planner", "retriever", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 1.0 |
| `nodes.planner.rank` | 1 |
| `nodes.planner.fixes` | 1 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 1.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | True |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.planner.predicted_failure_type` | other |
| `nodes.planner.failure_type_confidence` | 0.9999960756867761 |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | False |
| `nodes.retriever.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the planner as the root cause. When only the planner was corrected, the final answer became correct, attributing 100% blame to this agent. The failure type is predicted as other, which means a failure outside the four named types, such as misrouting a request or mishandling a decision, with a confidence of 100%. The retriever, critic, and executor each received 0% blame.

---

## B14

| Fact | Value |
|---|---|
| `original_correct` | True |
| `verdict` | not_failed |
| `primary_root_cause` | null |
| `root_causes` | [] |
| `contributors` | [] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `agents_tested` | ["planner", "retriever", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | True |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | True |
| `nodes.executor.correction_failed` | False |

**Explanation:**

> The pipeline's final answer was already correct, so there is no failure to explain.

---

## B15

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | critic |
| `root_causes` | ["critic"] |
| `contributors` | ["critic"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | context_truncation |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 1.0 |
| `nodes.critic.rank` | 1 |
| `nodes.critic.fixes` | 1 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 1.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | True |
| `nodes.critic.outcome_after_intervention` | True |
| `nodes.critic.correction_failed` | False |
| `nodes.critic.predicted_failure_type` | context_truncation |
| `nodes.critic.failure_type_confidence` | 0.9999933433940741 |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.context_truncation` | information the agent needed existed upstream but did not reach it |

**Explanation:**

> The final answer was wrong, and the causal test identifies the critic as the root cause. Correcting only the critic's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the critic's failure as context truncation (100% confidence), meaning information the agent needed existed upstream but did not reach it. Correcting any other agent alone left the answer wrong: the planner, the tool caller and the executor each have 0% blame.

---

## B16

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | planner |
| `root_causes` | ["planner"] |
| `contributors` | ["planner"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | other |
| `agents_tested` | ["planner", "retriever", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 1.0 |
| `nodes.planner.rank` | 1 |
| `nodes.planner.fixes` | 1 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 1.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | True |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.planner.predicted_failure_type` | other |
| `nodes.planner.failure_type_confidence` | 0.9999982069083 |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | False |
| `nodes.retriever.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |

**Explanation:**

> The pipeline's final answer was incorrect, and the causal test identifies the planner as the root cause. When only the planner was corrected, the final answer became correct, resulting in a blame of 100%. The failure type was predicted as other, which means a failure outside the four named types, such as misrouting a request or mishandling a decision, with a confidence of 100%. The retriever, critic, and executor each received 0% blame and did not fix the final answer when corrected individually.

---

## B17

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | retriever |
| `root_causes` | ["retriever"] |
| `contributors` | ["retriever"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | stale_retrieval |
| `agents_tested` | ["planner", "retriever", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 1.0 |
| `nodes.retriever.rank` | 1 |
| `nodes.retriever.fixes` | 1 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 1.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | True |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.retriever.predicted_failure_type` | stale_retrieval |
| `nodes.retriever.failure_type_confidence` | 0.9999966709538511 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.stale_retrieval` | a valid but wrong or outdated document was retrieved for the query |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the retriever as the root cause. When only the retriever was corrected, the final answer became correct, resulting in a blame of 100%. The predicted failure type is stale_retrieval, which means a valid but wrong or outdated document was retrieved for the query, with a confidence of 100%. The planner, critic, and executor each received a blame of 0%.

---

## B18

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller"] |
| `contributors` | ["tool_caller"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | hallucinated_tool_arg |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | False |
| `nodes.retriever.correction_failed` | False |
| `nodes.tool_caller.blame` | 1.0 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 1 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 1.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | hallucinated_tool_arg |
| `nodes.tool_caller.failure_type_confidence` | 0.9999964981913966 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.hallucinated_tool_arg` | a tool was called with a well-typed argument that is not grounded in the agent's input |

**Explanation:**

> The pipeline's final answer was incorrect, and the causal test identifies the tool caller as the root cause. When the tool caller alone was corrected, the final answer became correct, resulting in a blame share of 100 percent. The failure type is hallucinated_tool_arg, meaning a tool was called with a well-typed argument that is not grounded in the agent's input, with a confidence of 100 percent. The other agents, including the planner, retriever, critic, and executor, each received a blame share of 0 percent.

---

## B19

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller"] |
| `contributors` | ["tool_caller"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | schema_mismatch |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 1.0 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 1 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 1.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | schema_mismatch |
| `nodes.tool_caller.failure_type_confidence` | 0.9999958233299188 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.schema_mismatch` | a value did not match the type or format its consumer expects |

**Explanation:**

> The final answer was wrong, and the causal test identifies the tool caller as the root cause. Correcting only the tool caller's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the tool caller's failure as schema mismatch (100% confidence), meaning a value did not match the type or format its consumer expects. Correcting any other agent alone left the answer wrong: the planner, the critic and the executor each have 0% blame.

---

## B20

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | executor |
| `root_causes` | ["executor"] |
| `contributors` | ["executor"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | context_truncation |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | False |
| `nodes.retriever.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 1.0 |
| `nodes.executor.rank` | 1 |
| `nodes.executor.fixes` | 1 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 1.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | True |
| `nodes.executor.outcome_after_intervention` | True |
| `nodes.executor.correction_failed` | False |
| `nodes.executor.predicted_failure_type` | context_truncation |
| `nodes.executor.failure_type_confidence` | 0.9999943483562724 |
| `taxonomy.context_truncation` | information the agent needed existed upstream but did not reach it |

**Explanation:**

> The final answer was wrong, and the causal test identifies the executor as the root cause. Correcting only the executor's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the executor's failure as context truncation (100% confidence), meaning information the agent needed existed upstream but did not reach it. Correcting any other agent alone left the answer wrong: the planner, the retriever, the tool caller and the critic each have 0% blame.

---

## B21

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | joint_cause |
| `primary_root_cause` | retriever |
| `root_causes` | ["retriever", "executor"] |
| `contributors` | ["retriever", "executor"] |
| `tie` | True |
| `tie_break` | upstream_first |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | stale_retrieval |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.5 |
| `nodes.retriever.rank` | 1 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | True |
| `nodes.retriever.outcome_after_intervention` | False |
| `nodes.retriever.correction_failed` | False |
| `nodes.retriever.predicted_failure_type` | stale_retrieval |
| `nodes.retriever.failure_type_confidence` | 0.9999966709538511 |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.5 |
| `nodes.executor.rank` | 2 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | True |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `nodes.executor.predicted_failure_type` | other |
| `nodes.executor.failure_type_confidence` | 0.9999902883913704 |
| `joint.fixed` | True |
| `joint.repaired` | ["retriever", "executor"] |
| `joint.necessary` | ["retriever", "executor"] |
| `joint.leave_one_out.retriever` | False |
| `joint.leave_one_out.executor` | False |
| `joint.changed_fields.retriever` | ["category", "match_score", "matched_keywords", "policy_id", "policy_text"] |
| `joint.changed_fields.executor` | ["decision", "response_text"] |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |
| `taxonomy.stale_retrieval` | a valid but wrong or outdated document was retrieved for the query |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test established a joint cause with retriever and executor as root causes. Correcting either agent alone did not fix the final answer, but correcting them jointly made it correct, attributing 50% blame to each. For the retriever, the predicted failure type was stale_retrieval, meaning a valid but wrong or outdated document was retrieved, with 100% confidence. The planner, tool caller, and critic received 0% blame as their individual corrections did not change the final answer outcome.

---

## B22

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | planner |
| `root_causes` | ["planner"] |
| `contributors` | ["planner"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | other |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 1.0 |
| `nodes.planner.rank` | 1 |
| `nodes.planner.fixes` | 1 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 1.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | True |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.planner.predicted_failure_type` | other |
| `nodes.planner.failure_type_confidence` | 0.999998206908298 |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the planner as the root cause. When the planner alone was corrected, the outcome after intervention became correct with a blame of 100%. The predicted failure type is other, which means a failure outside the four named types, such as misrouting a request or mishandling a decision, with a 100% confidence. The tool caller, critic, and executor each received a blame of 0%.

---

## B23

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | planner |
| `root_causes` | ["planner"] |
| `contributors` | ["planner"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | other |
| `agents_tested` | ["planner", "retriever", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 1.0 |
| `nodes.planner.rank` | 1 |
| `nodes.planner.fixes` | 1 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 1.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | True |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.planner.predicted_failure_type` | other |
| `nodes.planner.failure_type_confidence` | 0.9999982069083 |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | False |
| `nodes.retriever.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |

**Explanation:**

> The final answer was wrong, and the causal test identifies the planner as the root cause. Correcting only the planner's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the planner's failure as other (100% confidence), meaning a failure outside the four named types, such as misrouting a request or mishandling a decision. Correcting any other agent alone left the answer wrong: the retriever, the critic and the executor each have 0% blame.

---

## B24

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | retriever |
| `root_causes` | ["retriever"] |
| `contributors` | ["retriever"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | stale_retrieval |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 1.0 |
| `nodes.retriever.rank` | 1 |
| `nodes.retriever.fixes` | 1 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 1.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | True |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.retriever.predicted_failure_type` | stale_retrieval |
| `nodes.retriever.failure_type_confidence` | 0.9999966709538511 |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.stale_retrieval` | a valid but wrong or outdated document was retrieved for the query |

**Explanation:**

> The final answer was wrong, and the causal test identifies the retriever as the root cause. Correcting only the retriever's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the retriever's failure as stale or wrong retrieval (100% confidence), meaning a valid but wrong or outdated document was retrieved for the query. Correcting any other agent alone left the answer wrong: the planner, the tool caller, the critic and the executor each have 0% blame.

---

## B25

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller"] |
| `contributors` | ["tool_caller"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | schema_mismatch |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 1.0 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 1 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 1.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | schema_mismatch |
| `nodes.tool_caller.failure_type_confidence` | 0.9999958233299188 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.schema_mismatch` | a value did not match the type or format its consumer expects |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the tool caller as the root cause. When only the tool caller was corrected, the final answer became correct, and this agent received 100% blame. The predicted failure type was schema mismatch, meaning a value did not match the type or format its consumer expects, with a confidence of 100%. The planner, critic, and executor each received 0% blame.

---

## B26

| Fact | Value |
|---|---|
| `original_correct` | True |
| `verdict` | not_failed |
| `primary_root_cause` | null |
| `root_causes` | [] |
| `contributors` | [] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | True |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | True |
| `nodes.executor.correction_failed` | False |

**Explanation:**

> The pipeline did not fail as the original answer was correct and the causal test identified no root cause. All tested agents including planner, retriever, tool caller, critic, and executor received 0% blame and caused no failures.

---

## B27

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | joint_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller", "executor"] |
| `contributors` | ["tool_caller", "executor"] |
| `tie` | True |
| `tie_break` | upstream_first |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | hallucinated_tool_arg |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.5 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | hallucinated_tool_arg |
| `nodes.tool_caller.failure_type_confidence` | 0.9999965019928788 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.5 |
| `nodes.executor.rank` | 2 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | True |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `nodes.executor.predicted_failure_type` | context_truncation |
| `nodes.executor.failure_type_confidence` | 0.9999956764796362 |
| `joint.fixed` | True |
| `joint.repaired` | ["tool_caller", "executor"] |
| `joint.necessary` | ["tool_caller", "executor"] |
| `joint.leave_one_out.tool_caller` | False |
| `joint.leave_one_out.executor` | False |
| `joint.changed_fields.tool_caller` | ["args", "error", "result"] |
| `joint.changed_fields.executor` | ["response_text"] |
| `taxonomy.context_truncation` | information the agent needed existed upstream but did not reach it |
| `taxonomy.hallucinated_tool_arg` | a tool was called with a well-typed argument that is not grounded in the agent's input |

**Explanation:**

> The final answer was wrong and no single correction fixed it; the causal test attributes the failure jointly to the tool caller and the executor. Correcting them together made the answer correct and leaving any one of them uncorrected kept it wrong, so the blame is split: the tool caller 50% and the executor 50%. The classifier labels the tool caller's failure as hallucinated tool argument (100% confidence), meaning a tool was called with a well-typed argument that is not grounded in the agent's input. The classifier labels the executor's failure as context truncation (100% confidence), meaning information the agent needed existed upstream but did not reach it. Correcting any other agent alone left the answer wrong: the planner and the critic each have 0% blame.

---

## B28

| Fact | Value |
|---|---|
| `original_correct` | True |
| `verdict` | not_failed |
| `primary_root_cause` | null |
| `root_causes` | [] |
| `contributors` | [] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | True |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | True |
| `nodes.executor.correction_failed` | False |

**Explanation:**

> The final answer was correct before any correction and the causal test identified no root cause. When the planner, retriever, tool caller, critic, and executor were each corrected alone, their blame was 0% and each outcome after intervention remained correct.

---

## B29

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller"] |
| `contributors` | ["tool_caller"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | schema_mismatch |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 1.0 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 1 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 1.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | schema_mismatch |
| `nodes.tool_caller.failure_type_confidence` | 0.9999958233299188 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.schema_mismatch` | a value did not match the type or format its consumer expects |

**Explanation:**

> The pipeline final answer was incorrect before any correction, and the causal test identifies the tool caller as the root cause. When only the tool caller was corrected, the final answer became correct, and its blame is 100%. The failure type is schema mismatch, meaning a value did not match the type or format its consumer expects, with a confidence of 100%. The planner, critic, and executor each have a blame of 0%.

---

## B30

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | planner |
| `root_causes` | ["planner"] |
| `contributors` | ["planner"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | other |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 1.0 |
| `nodes.planner.rank` | 1 |
| `nodes.planner.fixes` | 1 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 1.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | True |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.planner.predicted_failure_type` | other |
| `nodes.planner.failure_type_confidence` | 0.999998206908298 |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |

**Explanation:**

> The final answer was wrong, and the causal test identifies the planner as the root cause. Correcting only the planner's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the planner's failure as other (100% confidence), meaning a failure outside the four named types, such as misrouting a request or mishandling a decision. Correcting any other agent alone left the answer wrong: the tool caller, the critic and the executor each have 0% blame.

---

## B31

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller"] |
| `contributors` | ["tool_caller"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | hallucinated_tool_arg |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 1.0 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 1 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 1.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | hallucinated_tool_arg |
| `nodes.tool_caller.failure_type_confidence` | 0.999996329682822 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.hallucinated_tool_arg` | a tool was called with a well-typed argument that is not grounded in the agent's input |

**Explanation:**

> The final answer was wrong, and the causal test identifies the tool caller as the root cause. Correcting only the tool caller's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the tool caller's failure as hallucinated tool argument (100% confidence), meaning a tool was called with a well-typed argument that is not grounded in the agent's input. Correcting any other agent alone left the answer wrong: the planner, the critic and the executor each have 0% blame.

---

## B32

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | planner |
| `root_causes` | ["planner"] |
| `contributors` | ["planner"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | other |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 1.0 |
| `nodes.planner.rank` | 1 |
| `nodes.planner.fixes` | 1 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 1.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | True |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.planner.predicted_failure_type` | other |
| `nodes.planner.failure_type_confidence` | 0.999998206908298 |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the planner as the root cause. When only the planner was corrected, the final answer became correct, resulting in 100% blame attributed to this agent. The predicted failure type is other, which means a failure outside the four named types, such as misrouting a request or mishandling a decision, with a confidence of 100%. The tool caller, critic, and executor each received 0% blame as their corrections did not fix the final answer.

---

## B33

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | critic |
| `root_causes` | ["critic"] |
| `contributors` | ["critic"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | context_truncation |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 1.0 |
| `nodes.critic.rank` | 1 |
| `nodes.critic.fixes` | 1 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 1.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | True |
| `nodes.critic.outcome_after_intervention` | True |
| `nodes.critic.correction_failed` | False |
| `nodes.critic.predicted_failure_type` | context_truncation |
| `nodes.critic.failure_type_confidence` | 0.9999933433940741 |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.context_truncation` | information the agent needed existed upstream but did not reach it |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the critic as the root cause. When only the critic was corrected, the final answer became correct, resulting in a blame of 100 percent. The failure type is context_truncation, meaning information the agent needed existed upstream but did not reach it, with a confidence of 100 percent. The planner, tool caller, and executor each received a blame of 0 percent.

---

## B34

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | retriever |
| `root_causes` | ["retriever"] |
| `contributors` | ["retriever"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | stale_retrieval |
| `agents_tested` | ["planner", "retriever", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 1.0 |
| `nodes.retriever.rank` | 1 |
| `nodes.retriever.fixes` | 1 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 1.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | True |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.retriever.predicted_failure_type` | stale_retrieval |
| `nodes.retriever.failure_type_confidence` | 0.9999966709538511 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.stale_retrieval` | a valid but wrong or outdated document was retrieved for the query |

**Explanation:**

> The final answer was wrong, and the causal test identifies the retriever as the root cause. Correcting only the retriever's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the retriever's failure as stale or wrong retrieval (100% confidence), meaning a valid but wrong or outdated document was retrieved for the query. Correcting any other agent alone left the answer wrong: the planner, the critic and the executor each have 0% blame.

---

## B35

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | planner |
| `root_causes` | ["planner"] |
| `contributors` | ["planner"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | other |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 1.0 |
| `nodes.planner.rank` | 1 |
| `nodes.planner.fixes` | 1 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 1.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | True |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.planner.predicted_failure_type` | other |
| `nodes.planner.failure_type_confidence` | 0.999998206908298 |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |

**Explanation:**

> The final answer was wrong, and the causal test identifies the planner as the root cause. Correcting only the planner's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the planner's failure as other (100% confidence), meaning a failure outside the four named types, such as misrouting a request or mishandling a decision. Correcting any other agent alone left the answer wrong: the tool caller, the critic and the executor each have 0% blame.

---

## B36

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller"] |
| `contributors` | ["tool_caller"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | hallucinated_tool_arg |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 1.0 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 1 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 1.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | hallucinated_tool_arg |
| `nodes.tool_caller.failure_type_confidence` | 0.9999850561163247 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.hallucinated_tool_arg` | a tool was called with a well-typed argument that is not grounded in the agent's input |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the tool caller as the root cause. When only the tool caller was corrected, the final answer became correct, resulting in a blame of 100% for this agent. The failure type was predicted as hallucinated_tool_arg, meaning a tool was called with a well-typed argument that is not grounded in the agent's input, with a confidence of 100%. The other tested agents, including the planner, critic, and executor, each received 0% blame.

---

## B37

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | retriever |
| `root_causes` | ["retriever"] |
| `contributors` | ["retriever"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | stale_retrieval |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 1.0 |
| `nodes.retriever.rank` | 1 |
| `nodes.retriever.fixes` | 1 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 1.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | True |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.retriever.predicted_failure_type` | stale_retrieval |
| `nodes.retriever.failure_type_confidence` | 0.9999966709538523 |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.stale_retrieval` | a valid but wrong or outdated document was retrieved for the query |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the retriever as the root cause. When the retriever alone was corrected, the final answer became correct, and 100% of the failure blame was attributed to this agent. The failure type was predicted as stale retrieval, meaning a valid but wrong or outdated document was retrieved for the query, with a confidence of 100%. The planner, tool caller, critic, and executor each received 0% blame as correcting them did not fix the final answer.

---

## B38

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | retriever |
| `root_causes` | ["retriever"] |
| `contributors` | ["retriever"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | stale_retrieval |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 1.0 |
| `nodes.retriever.rank` | 1 |
| `nodes.retriever.fixes` | 1 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 1.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | True |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.retriever.predicted_failure_type` | stale_retrieval |
| `nodes.retriever.failure_type_confidence` | 0.9999966709538523 |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.stale_retrieval` | a valid but wrong or outdated document was retrieved for the query |

**Explanation:**

> The final answer was wrong, and the causal test identifies the retriever as the root cause. Correcting only the retriever's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the retriever's failure as stale or wrong retrieval (100% confidence), meaning a valid but wrong or outdated document was retrieved for the query. Correcting any other agent alone left the answer wrong: the planner, the tool caller, the critic and the executor each have 0% blame.

---

## B39

| Fact | Value |
|---|---|
| `original_correct` | True |
| `verdict` | not_failed |
| `primary_root_cause` | null |
| `root_causes` | [] |
| `contributors` | [] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `agents_tested` | ["planner", "retriever", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | True |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | True |
| `nodes.executor.correction_failed` | False |

**Explanation:**

> The pipeline did not fail as the original final answer was correct, so the causal test identified no root cause. When each of the agents planner, retriever, critic, and executor was individually tested with a corrected output, the outcome after intervention remained correct, resulting in zero blame for all tested agents.

---

## B40

| Fact | Value |
|---|---|
| `original_correct` | True |
| `verdict` | not_failed |
| `primary_root_cause` | null |
| `root_causes` | [] |
| `contributors` | [] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | True |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | True |
| `nodes.executor.correction_failed` | False |

**Explanation:**

> The final answer was correct before any correction and the causal test identified no root cause. When the planner, retriever, tool caller, critic, and executor were each corrected alone, the final answer outcome after intervention remained correct and each received a blame of 0.0 percent.

---

## B41

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller"] |
| `contributors` | ["tool_caller"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | hallucinated_tool_arg |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | False |
| `nodes.retriever.correction_failed` | False |
| `nodes.tool_caller.blame` | 1.0 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 1 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 1.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | hallucinated_tool_arg |
| `nodes.tool_caller.failure_type_confidence` | 0.9999964981913966 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.hallucinated_tool_arg` | a tool was called with a well-typed argument that is not grounded in the agent's input |

**Explanation:**

> The final answer was wrong, and the causal test identifies the tool caller as the root cause. Correcting only the tool caller's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the tool caller's failure as hallucinated tool argument (100% confidence), meaning a tool was called with a well-typed argument that is not grounded in the agent's input. Correcting any other agent alone left the answer wrong: the planner, the retriever, the critic and the executor each have 0% blame.

---

## B42

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | planner |
| `root_causes` | ["planner"] |
| `contributors` | ["planner"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | other |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 1.0 |
| `nodes.planner.rank` | 1 |
| `nodes.planner.fixes` | 1 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 1.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | True |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.planner.predicted_failure_type` | other |
| `nodes.planner.failure_type_confidence` | 0.9999982069082967 |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | False |
| `nodes.retriever.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.other` | a failure outside the four named types, such as misrouting a request or mishandling a decision |

**Explanation:**

> The final answer was wrong, and the causal test identifies the planner as the root cause. Correcting only the planner's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the planner's failure as other (100% confidence), meaning a failure outside the four named types, such as misrouting a request or mishandling a decision. Correcting any other agent alone left the answer wrong: the retriever, the tool caller, the critic and the executor each have 0% blame.

---

## B43

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller"] |
| `contributors` | ["tool_caller"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | schema_mismatch |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 1.0 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 1 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 1.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | schema_mismatch |
| `nodes.tool_caller.failure_type_confidence` | 0.9999958233299188 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.schema_mismatch` | a value did not match the type or format its consumer expects |

**Explanation:**

> The pipeline final answer was not correct before any correction, and the primary root cause is the tool caller. When the tool caller alone was corrected, the final answer became correct, attributing 100% blame to it. The failure type was predicted as schema mismatch, meaning a value did not match the type or format its consumer expects, with a confidence of 100%. The planner, critic, and executor each received 0% blame.

---

## B44

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller"] |
| `contributors` | ["tool_caller"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | hallucinated_tool_arg |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 1.0 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 1 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 1.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | hallucinated_tool_arg |
| `nodes.tool_caller.failure_type_confidence` | 0.999996329682822 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.hallucinated_tool_arg` | a tool was called with a well-typed argument that is not grounded in the agent's input |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the tool caller as the root cause. Correcting only the tool caller made the final answer correct, resulting in a blame of 100%. The predicted failure type is hallucinated tool arg, which means a tool was called with a well-typed argument that is not grounded in the agent's input, with a confidence of 100%. The planner, critic, and executor each received a blame of 0%.

---

## B45

| Fact | Value |
|---|---|
| `original_correct` | True |
| `verdict` | not_failed |
| `primary_root_cause` | null |
| `root_causes` | [] |
| `contributors` | [] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | True |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | True |
| `nodes.executor.correction_failed` | False |

**Explanation:**

> The pipeline's final answer was already correct, so there is no failure to explain.

---

## B46

| Fact | Value |
|---|---|
| `original_correct` | True |
| `verdict` | not_failed |
| `primary_root_cause` | null |
| `root_causes` | [] |
| `contributors` | [] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | True |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | True |
| `nodes.retriever.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | True |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | True |
| `nodes.executor.correction_failed` | False |

**Explanation:**

> The pipeline's final answer was already correct, so there is no failure to explain.

---

## B47

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | executor |
| `root_causes` | ["executor"] |
| `contributors` | ["executor"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | context_truncation |
| `agents_tested` | ["planner", "retriever", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 5 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.retriever.blame` | 0.0 |
| `nodes.retriever.fixes` | 0 |
| `nodes.retriever.valid_trials` | 1 |
| `nodes.retriever.sufficiency` | 0.0 |
| `nodes.retriever.breaks` | 0 |
| `nodes.retriever.changed` | False |
| `nodes.retriever.outcome_after_intervention` | False |
| `nodes.retriever.correction_failed` | False |
| `nodes.tool_caller.blame` | 0.0 |
| `nodes.tool_caller.fixes` | 0 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 0.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | False |
| `nodes.tool_caller.outcome_after_intervention` | False |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 1.0 |
| `nodes.executor.rank` | 1 |
| `nodes.executor.fixes` | 1 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 1.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | True |
| `nodes.executor.outcome_after_intervention` | True |
| `nodes.executor.correction_failed` | False |
| `nodes.executor.predicted_failure_type` | context_truncation |
| `nodes.executor.failure_type_confidence` | 0.9999943483562724 |
| `taxonomy.context_truncation` | information the agent needed existed upstream but did not reach it |

**Explanation:**

> The pipeline's final answer was incorrect before any correction, and the causal test identifies the executor as the primary root cause. When only the executor was corrected, the final answer became correct, resulting in a blame of 100%. The failure type was predicted as context_truncation, meaning information the agent needed existed upstream but did not reach it, with a confidence of 100%. The other agents tested—planner, retriever, tool caller, and critic—all received 0% blame.

---

## B48

| Fact | Value |
|---|---|
| `original_correct` | False |
| `verdict` | root_cause |
| `primary_root_cause` | tool_caller |
| `root_causes` | ["tool_caller"] |
| `contributors` | ["tool_caller"] |
| `tie` | False |
| `corrector` | reference |
| `trials_per_node` | 1 |
| `failure_type` | schema_mismatch |
| `agents_tested` | ["planner", "tool_caller", "critic", "executor"] |
| `n_agents_tested` | 4 |
| `nodes.planner.blame` | 0.0 |
| `nodes.planner.fixes` | 0 |
| `nodes.planner.valid_trials` | 1 |
| `nodes.planner.sufficiency` | 0.0 |
| `nodes.planner.breaks` | 0 |
| `nodes.planner.changed` | False |
| `nodes.planner.outcome_after_intervention` | False |
| `nodes.planner.correction_failed` | False |
| `nodes.tool_caller.blame` | 1.0 |
| `nodes.tool_caller.rank` | 1 |
| `nodes.tool_caller.fixes` | 1 |
| `nodes.tool_caller.valid_trials` | 1 |
| `nodes.tool_caller.sufficiency` | 1.0 |
| `nodes.tool_caller.breaks` | 0 |
| `nodes.tool_caller.changed` | True |
| `nodes.tool_caller.outcome_after_intervention` | True |
| `nodes.tool_caller.correction_failed` | False |
| `nodes.tool_caller.predicted_failure_type` | schema_mismatch |
| `nodes.tool_caller.failure_type_confidence` | 0.9999958233299188 |
| `nodes.critic.blame` | 0.0 |
| `nodes.critic.fixes` | 0 |
| `nodes.critic.valid_trials` | 1 |
| `nodes.critic.sufficiency` | 0.0 |
| `nodes.critic.breaks` | 0 |
| `nodes.critic.changed` | False |
| `nodes.critic.outcome_after_intervention` | False |
| `nodes.critic.correction_failed` | False |
| `nodes.executor.blame` | 0.0 |
| `nodes.executor.fixes` | 0 |
| `nodes.executor.valid_trials` | 1 |
| `nodes.executor.sufficiency` | 0.0 |
| `nodes.executor.breaks` | 0 |
| `nodes.executor.changed` | False |
| `nodes.executor.outcome_after_intervention` | False |
| `nodes.executor.correction_failed` | False |
| `taxonomy.schema_mismatch` | a value did not match the type or format its consumer expects |

**Explanation:**

> The final answer was wrong, and the causal test identifies the tool caller as the root cause. Correcting only the tool caller's output made the final answer correct in 1 of 1 replay trials, so it carries 100% of the blame. The classifier labels the tool caller's failure as schema mismatch (100% confidence), meaning a value did not match the type or format its consumer expects. Correcting any other agent alone left the answer wrong: the planner, the critic and the executor each have 0% blame.

