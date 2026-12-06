# CausalTrace — Phase 2 validation results (CT-2.5.1)

- **When:** 2026-12-06 10:58 UTC
- **Backend:** offline
- **Corrector:** reference, trials/agent = 1
- **Wall time:** 0.2 s

| Case | Run correct? | Verdict | planner | retriever | tool_caller | critic | executor | Expected | Result |
|---|---|---|---|---|---|---|---|---|---|
| golden-1 | True | not_failed | 0% | – | 0% | 0% | 0% | no blame | PASS |
| golden-2 | True | not_failed | 0% | 0% | 0% | 0% | 0% | no blame | PASS |
| golden-3 | True | not_failed | 0% | 0% | 0% | 0% | 0% | no blame | PASS |
| golden-4 | True | not_failed | 0% | 0% | – | 0% | 0% | no blame | PASS |
| golden-5 | True | not_failed | 0% | – | 0% | 0% | 0% | no blame | PASS |
| injected-hallucinated-tool-arg-1 | False | root_cause | 0% | – | 100% | 0% | 0% | top = tool_caller | PASS |
| injected-schema-mismatch-1 | False | root_cause | 0% | – | 100% | 0% | 0% | top = tool_caller | PASS |
| injected-stale-retrieval-1 | False | root_cause | 0% | 100% | 0% | 0% | 0% | top = retriever | PASS |
| injected-context-truncation-1 | False | root_cause | 0% | 0% | 0% | 100% | 0% | top = critic | PASS |
| injected-multi-fault-1 | False | joint_cause | 0% | 50% | 0% | 50% | 0% | joint retriever + critic | PASS |

## Summary

- Top-blamed agent = ground truth: **4/4** injected cases
- Mean blame on the ground-truth agent: **100.0%**
- False positives on correct runs: **0/5** golden cases
- Joint attribution correct: **1/1** multi-fault cases
- Cost: 8 downstream replays, 57 corrections, 0 LLM tokens
- **Overall: PASS** (10/10 checks)
