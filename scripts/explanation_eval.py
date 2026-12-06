"""
CT-3.2.4 — human-eval kit for generated explanations.

Generates explanations for a fixed set of 15 runs (every verdict shape,
every fault mechanism, all 5 agents), offline (no Postgres), and writes a
review sheet for a human reader:

    docs/results/explanation_eval_v1_<generator>.md    each explanation, its
                                                        citations and the cited
                                                        fact values
    docs/results/explanation_eval_v1_<generator>.csv   one row per explanation
                                                        with blank columns for
                                                        the reviewer

The reviewer reads each explanation against ITS facts only, and fills in the
CSV: `supported` (y/n: is every claim backed by the cited facts?),
`unsupported_claims` (quote them), `clarity` (1-5), `reviewer`, `notes`.
Then:

    python scripts/explanation_eval.py --summarize docs/results/explanation_eval_v1_llm.csv

prints the unsupported-claim rate and the flagged items (paste it into
docs/CausalTrace_Explanation_Generator.md §7).

Usage (repo root, venv active):
    python scripts/explanation_eval.py                         # LLM (needs GEMINI_API_KEY)
    python scripts/explanation_eval.py --generator template    # offline baseline
    python scripts/explanation_eval.py --rpm 10                # pace LLM calls (free tier)

Exit codes: 0 ok, 2 bad input, 4 LLM unavailable.
"""
import argparse
import csv
import io
import os
import sys
import time
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "agents"))

from causal_engine.blame import score_trace  # noqa: E402
from causal_engine.cases import CASES_BY_NAME, MULTI_FAULT_CASES, run_case  # noqa: E402
from causal_engine.intervention import ReferenceCorrector  # noqa: E402
from classifier.scenarios import generate_scenarios  # noqa: E402
from classifier.tagging import tag_report  # noqa: E402
from explain.facts import build_facts  # noqa: E402
from explain.format import format_explanation  # noqa: E402
from explain.generator import GENERATORS, LLMExplainer, template_explanation  # noqa: E402

RESULTS = Path(ROOT) / "docs" / "results"

# (item id, source, name, score_trace kwargs)
EVAL_SET = [
    ("E01", "seed", "injected-hallucinated-tool-arg-1", {}),
    ("E02", "seed", "injected-schema-mismatch-1", {}),
    ("E03", "seed", "injected-stale-retrieval-1", {}),
    ("E04", "seed", "injected-context-truncation-1", {}),
    ("E05", "seed", "injected-multi-fault-1", {}),                              # joint_cause
    ("E06", "seed", "injected-multi-fault-1", {"joint_fallback": False}),      # unattributed
    ("E07", "seed", "golden-2", {}),                                            # not_failed
    ("E08", "grid", "return_eligibility:1042:t0:planner.force_query_type=order_status", {}),
    ("E09", "grid", "return_eligibility:1042:t0:executor.force_decision=not_eligible", {}),
    ("E10", "grid", "policy_question:standard:t0:executor.drop_context_fields=policy_text", {}),
    ("E11", "grid", "refund:1061:t1:critic.truncate_fields=refund_amount", {}),
    ("E12", "grid", "refund:1073:t0:tool_caller.force_amount=0.0", {}),
    ("E13", "grid", "refund:1042:t1:tool_caller.force_amount=True", {}),
    ("E14", "grid", "order_status:1099:t2:tool_caller.force_order_id=9999", {}),
    ("E15", "grid", "policy_question:electronics:t1:retriever.force_policy_id=gift_cards_non_returnable", {}),
]
REVIEW_COLUMNS = ("supported", "unsupported_claims", "clarity", "reviewer", "notes")
CSV_COLUMNS = ("item", "case", "verdict", "injected", "generator", "model_used", "guardrail_attempts",
               "fallback", "text") + REVIEW_COLUMNS


def eval_cases() -> list[tuple]:
    """(item, case dict, score kwargs, injected label) for the 15 eval runs."""
    grid = {s.name: s for s in generate_scenarios()}
    multi = {c["name"]: c for c in MULTI_FAULT_CASES}
    out = []
    for item, source, name, kwargs in EVAL_SET:
        if source == "seed":
            case = CASES_BY_NAME.get(name) or multi.get(name)
        else:
            case = grid[name].as_test_case() if name in grid else None
        if case is None:
            raise KeyError(f"{item}: unknown case {name!r}")
        injected = case.get("failure_type") or "-"
        if case.get("ground_truth_blamed_node_role"):
            injected = f"{injected} @ {case['ground_truth_blamed_node_role']}"
        out.append((item, case, kwargs, injected))
    return out


def facts_for(case: dict, kwargs: dict) -> dict:
    trace, _, _ = run_case(case)
    report = score_trace(trace, ReferenceCorrector(), case, **kwargs)
    tag_report(report, trace)
    return build_facts(report.to_dict())


def generate(generator: str, rpm: float = 0.0) -> list[dict]:
    explainer = None
    if generator == "llm":
        from api.services import get_llm_client

        explainer = LLMExplainer(get_llm_client())
    rows = []
    for i, (item, case, kwargs, injected) in enumerate(eval_cases()):
        if explainer and rpm and i:
            time.sleep(60.0 / rpm)
        facts = facts_for(case, kwargs)
        exp = (explainer.explain(facts) if explainer else template_explanation(facts)).to_dict()
        rows.append({"item": item, "case": case["name"], "injected": injected, "explanation": exp})
    return rows


def render_sheet(rows: list[dict], generator: str) -> str:
    n_fallback = sum(bool(r["explanation"]["guardrail"].get("fallback_reason")) for r in rows)
    first_try = sum(r["explanation"]["guardrail"].get("attempts") == 1 for r in rows)
    L = [f"# Explanation human-eval sheet — `{generator}` generator (CT-3.2.4)", "",
         "Generated by `python scripts/explanation_eval.py"
         + ("" if generator == "llm" else " --generator template") + "`. Do not edit by hand;",
         f"record judgements in `explanation_eval_v1_{generator}.csv`.", "",
         "**How to review.** For each item, read the explanation and check every sentence against the facts",
         "it cites (listed under it, with values). Mark `supported = n` if ANY claim is not established by",
         "those facts: an agent, number, failure type or cause that isn't there, or any statement about the",
         "run's data (queries, orders, policies), which the generator never saw. The `injected` column is",
         "ground truth for context only; the explanation is judged against its facts, not against it.", "",
         f"Items: {len(rows)}. All passed the automatic guardrails"
         + (f"; {first_try} on the first LLM attempt, {n_fallback} fell back to the template."
            if generator == "llm" else " (template generator: no LLM calls)."), ""]
    for r in rows:
        exp = r["explanation"]
        L += [f"## {r['item']} — `{r['case']}`", "",
              f"verdict `{exp['facts'].get('verdict')}` · injected: {r['injected']}", "",
              "```", format_explanation(exp), "```", ""]
    return "\n".join(L)


def render_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, lineterminator="\n")
    w.writeheader()
    for r in rows:
        exp = r["explanation"]
        w.writerow({
            "item": r["item"], "case": r["case"], "verdict": exp["facts"].get("verdict"),
            "injected": r["injected"], "generator": exp["generator"], "model_used": exp["model_used"] or "",
            "guardrail_attempts": exp["guardrail"].get("attempts", 0),
            "fallback": "y" if exp["guardrail"].get("fallback_reason") else "n",
            "text": exp["text"], **{c: "" for c in REVIEW_COLUMNS},
        })
    return buf.getvalue()


def summarize(path: Path) -> str:
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    reviewed = [r for r in rows if (r.get("supported") or "").strip().lower() in ("y", "n")]
    flagged = [r for r in reviewed if r["supported"].strip().lower() == "n"]
    clarity = [int(r["clarity"]) for r in reviewed if (r.get("clarity") or "").strip().isdigit()]
    gens = sorted({r["generator"] for r in rows})
    L = [f"Explanation human eval — {path.name}", "",
         f"- explanations: {len(rows)} (generator: {', '.join(gens)}); reviewed: {len(reviewed)}",
         f"- with an unsupported claim: {len(flagged)}"
         + (f" ({100 * len(flagged) / len(reviewed):.0f}% of reviewed)" if reviewed else ""),
         f"- template fallbacks: {sum(r.get('fallback') == 'y' for r in rows)}"]
    if clarity:
        L.append(f"- mean clarity: {sum(clarity) / len(clarity):.1f} / 5")
    for r in flagged:
        L.append(f"- FLAGGED {r['item']} ({r['case']}): {r.get('unsupported_claims') or '(no quote)'}"
                 + (f" — {r['notes']}" if r.get("notes") else ""))
    if len(reviewed) < len(rows):
        L.append(f"- NOT REVIEWED: {', '.join(r['item'] for r in rows if r not in reviewed)}")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--generator", choices=GENERATORS, default="llm")
    ap.add_argument("--out-dir", type=Path, default=RESULTS)
    ap.add_argument("--rpm", type=float, default=0.0, help="LLM requests/minute cap")
    ap.add_argument("--summarize", type=Path, metavar="CSV", help="summarize a reviewed CSV and exit")
    args = ap.parse_args(argv)

    if args.summarize:
        if not args.summarize.exists():
            print(f"error: {args.summarize} not found", file=sys.stderr)
            return 2
        print(summarize(args.summarize))
        return 0

    from api.services import LLMUnavailableError

    try:
        rows = generate(args.generator, args.rpm)
    except LLMUnavailableError as exc:
        print(f"error: LLM unavailable: {exc} (or use --generator template)", file=sys.stderr)
        return 4
    args.out_dir.mkdir(parents=True, exist_ok=True)
    md = args.out_dir / f"explanation_eval_v1_{args.generator}.md"
    cs = args.out_dir / f"explanation_eval_v1_{args.generator}.csv"
    if cs.exists() and args.generator == "llm":
        backup = cs.with_suffix(".csv.bak")
        cs.replace(backup)  # never overwrite a sheet someone may have been filling in
        print(f"moved the existing sheet to {backup}")
    md.write_text(render_sheet(rows, args.generator), encoding="utf-8")
    cs.write_text(render_csv(rows), encoding="utf-8")
    print(f"wrote {md}\nwrote {cs}\nreview the sheet, fill in the CSV, then: "
          f"python scripts/explanation_eval.py --summarize {cs}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
