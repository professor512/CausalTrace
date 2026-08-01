# CausalTrace Project
## LLM API Cost Estimation Documentation

**Task ID:** CT-0.2.9

## Objective

Estimate the approximate cost of using an LLM API throughout the development, testing, evaluation, and demonstration phases of the CausalTrace project.

## Project Context

According to the project brief, the LLM is primarily used for explanation generation and producing corrected outputs during counterfactual replay. A lightweight model such as GPT-4o mini (or an equivalent small LLM) is assumed for this estimate.

## Assumptions

- Development & debugging: ~2,000 API calls
- Counterfactual replay testing: ~3,000 API calls
- Evaluation/benchmark testing: ~2,000 API calls
- Final demo & miscellaneous: ~500 API calls
- **Total estimated API calls:** ~7,500
- **Average tokens per request:** ~1,500
- **Total estimated token usage:** ~11 million tokens

## Estimated Cost

Using a lightweight LLM such as GPT-4o mini:

- **Estimated API cost:** $300–$500
- **Recommended project budget:** $500
- **Safe upper budget (extra testing):** $1,000

## Notes

This is a rough engineering estimate prepared during the planning phase. The actual cost depends on the final LLM selected, prompt size, response length, and the number of counterfactual replay executions. The estimate should be revised after implementation if usage differs from the assumptions above.
