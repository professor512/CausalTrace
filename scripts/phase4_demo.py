"""
CT-4.6.2 — Phase 4 milestone demo: the full 3-screen flow, with the
evaluation numbers to cite.

    Screen 1 run list -> Screen 2 replay + blame + explanation
      -> Screen 3 drill-down (mechanism, downstream effect, suggested fix)
      -> "does it work?": real evaluation numbers

Like the Phase 3 demo, the demo happens in the browser and this script sets
it up and keeps the presenter on track. It:

  1. checks the stack is up;
  2. prepares the run list (a correct run and one run per failure type,
     replayed with the reference corrector, classified and explained) and
     checks each against its ground truth;
  3. with --rehearse, runs the live step once on a spare run through the API,
     and checks Screen 3 for the root cause: blamed, mechanism, downstream
     effect and suggested fix;
  4. creates the hero run (stale retrieval), deliberately not replayed;
  5. prints the numbers to cite, read from the generated
     docs/results/eval_v1_metrics.md (so the talk never drifts from the
     results), and the walk-through.

Stdlib only; it talks to the stack through the dashboard's nginx, which adds
the API key.

Usage (repo root):
    python scripts/phase4_demo.py --open --pause    # prepare + guided walk-through
    python scripts/phase4_demo.py --rehearse        # also check the live step and Screen 3 via the API
    python scripts/phase4_demo.py --numbers         # just the numbers to cite (no stack needed)

Exit code: 0 if everything matches, 1 if a run doesn't match its ground truth
(or the numbers can't be read), 2 if the stack is unreachable or errors.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
import webbrowser
from pathlib import Path
from typing import Optional

try:  # run as a script (scripts/ on sys.path) or imported as scripts.phase4_demo (tests)
    from phase3_demo import BACKGROUND, HERO, DemoError, Prepared, Stack, outcome, prepare
    from smoke_stack import SmokeFailure, json_of, request, wait_for
except ImportError:  # pragma: no cover
    from scripts.phase3_demo import BACKGROUND, HERO, DemoError, Prepared, Stack, outcome, prepare
    from scripts.smoke_stack import SmokeFailure, json_of, request, wait_for

METRICS = Path(__file__).resolve().parents[1] / "docs" / "results" / "eval_v1_metrics.md"

# (key, section heading the row is under, row label regex, value regex)
_RATE = r"(\d+(?:\.\d+)?%) \((\d+(?:\.\d+)?/\d+)"
_P = r"(\d+(?:\.\d+)?(?:e-?\d+)?)"
_ROWS = (
    ("ref_top1", "## 1.", r"\| Top-1: primary root cause is a true root", _RATE),
    ("ref_false_alarm", "## 1.", r"\| False alarm: blames an agent", _RATE),
    ("ref_joint", "## 1.", r"\| Joint causes found as joint", _RATE),
    ("classifier", "## 2.", r"\| conditional \|", _RATE),
    ("log_heuristic", "## 3.", r"\| Log heuristic", _RATE),
    ("llm_top1", "## 5.", r"\| Sampled dataset items", _RATE),
    ("organic", "## 5.", r"\| Organic failures", _RATE),
    ("llm_traces", "## 5.", r"\| LLM-agent traces", _RATE),
)


def headline(path: Optional[Path] = None) -> dict[str, Optional[str]]:
    """The numbers to cite, read from the generated metrics file. A value is
    None if its row isn't there (the file was regenerated in a new shape)."""
    text = (path or METRICS).read_text(encoding="utf-8")
    sections: dict[str, str] = {}
    current = ""
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[:5]
        sections[current] = sections.get(current, "") + line + "\n"
    out: dict[str, Optional[str]] = {}
    for key, section, label, value in _ROWS:
        m = re.search(label + r".*?" + value, sections.get(section, ""))
        out[key] = f"{m.group(1)} ({m.group(2)})" if m else None
    m = re.search(r"CausalTrace alone right on (\d+) items, the baseline alone on (\d+); exact McNemar p = " + _P, text)
    out["vs_baseline"] = (f"right on {m.group(1)} items the heuristic misses; the reverse: {m.group(2)} "
                          f"(p = {m.group(3)})") if m else None
    m = re.search(r"Top-1 changes: (\d+) fixed, (\d+) broken \(McNemar p = " + _P + r"\)", text)
    out["v2_refinement"] = f"{m.group(1)} misses fixed, {m.group(2)} broken (p = {m.group(3)})" if m else None
    return out


def numbers_card(h: dict[str, Optional[str]]) -> list[str]:
    def v(key: str) -> str:
        return h.get(key) or "(not in the metrics file)"

    return [
        "NUMBERS TO CITE (held-out eval-v1 test split; docs/results/eval_v1_metrics.md)",
        f"  With a correct correction (oracle), root cause found ..... {v('ref_top1')} of failures",
        f"  Blames an agent on a correct run ........................ {v('ref_false_alarm')}",
        f"  Two-fault joint causes found as joint ................... {v('ref_joint')}",
        f"  Best log-reading baseline ............................... {v('log_heuristic')}",
        f"    vs the baseline: {v('vs_baseline')}",
        f"  Without knowing the fault (LLM corrector, sampled) ...... {v('llm_top1')}",
        f"  Real pipeline bug, no injected fault (organic) .......... {v('organic')}  (the oracle: 0)",
        f"  Recorded Gemini-agent failures (LLM corrector v1) ....... {v('llm_traces')}",
        f"  Corrector prompt v2 (read-only data, no compensation) ... {v('v2_refinement')}",
        f"  Failure type of the blamed agent (classifier v2) ........ {v('classifier')}",
    ]


def check_drilldown(stack: Stack, run_id: str, role: str) -> list[str]:
    """Screen 3 for the root cause: blamed, with mechanism, propagation and fix."""
    status, _, text = request("GET", f"{stack.api}/runs/{run_id}/agents/{role}", timeout=60)
    if status != 200:
        raise DemoError(f"GET /runs/{run_id}/agents/{role} -> {status}: {text[:300]}")
    d = json_of(text, "drilldown")
    problems = []
    if d.get("status") != "blamed":
        problems.append(f"Screen 3 status {d.get('status')!r}, expected 'blamed'")
    for part in ("mechanism", "propagation", "fix"):
        if not d.get(part):
            problems.append(f"Screen 3 has no {part}")
    return problems


def walkthrough(stack: Stack, hero: Prepared, others: list[Prepared],
                h: dict[str, Optional[str]]) -> list[tuple[str, str, str]]:
    """(title, do, say) per step."""
    golden = next((p for p in others if p.case.verdict == "not_failed"), None)
    joint = next((p for p in others if p.case.verdict == "joint_cause"), None)

    def v(key: str, fallback: str) -> str:
        return (h.get(key) or fallback).split(" (")[0]

    steps = [
        ("1  The problem (Screen 1, run list)",
         f"Open {stack.url('/')}. Point at the 'Wrong answer' pills; filter Outcome: Wrong, then All.",
         "Five agents answer customer questions, and every step is recorded. Some answers are wrong, and "
         "the logs look fine: no errors, no exceptions. Which agent caused it?"),
        ("2  A failed run (Screen 2, before the replay)",
         f"Open the newest stale-retrieval run: {stack.url(f'/runs/{hero.run_id}')}. All agents gray.",
         "Headphones bought 20 days ago: the bot says they can be returned; electronics have a 14-day window. "
         "One agent is broken, and CausalTrace isn't told which."),
        ("3  Replay with fix (live)",
         "Corrector: Reference. Click 'Replay with fix'.",
         "For each agent: correct its output, re-run everything after it in a sandbox, and check the final "
         "answer. Evidence, not a guess."),
        ("4  Blame, failure type, explanation",
         "Retriever dark red, 100%, ROOT CAUSE ring, 'Stale retrieval'. Click 'Use template (no LLM)', open "
         "Evidence.",
         "Only fixing the retriever makes the answer right, so it carries all the blame. The classifier names "
         "the failure; the explanation cites only replay facts."),
        ("5  Why it failed (Screen 3, drill-down)",
         "Click 'See why the retriever failed ->'. Show 'Wrong document retrieved', the document ranking, "
         "actual vs corrected output; click 'Trace downstream effect', then 'Suggest a fix'.",
         "The 14-day electronics policy scores higher for this query but the 30-day one was returned. "
         "Swap in the right document and watch the critic's decision and the final answer flip. And here's "
         "where to fix it."),
        ("6  Does it work? (the evaluation)",
         "Show the numbers card printed above (or Evaluation Report Table 1).",
         f"On 670 held-out runs, with a correct correction it finds the root cause in {v('ref_top1', '100%')} "
         f"of failures and never blames anyone on a correct run. Reading the logs gets {v('log_heuristic', 'about half')}: "
         "most faults leave no error. Without being told the fault, an LLM corrector still finds "
         f"{v('llm_top1', '92%')}, plus the real pipeline bug the oracle can't see at all."),
        ("7  What we learned (refinement)",
         "Evaluation Report §4.3, Table 5.",
         "Every miss had one cause: the agent read data its trace didn't record, so a correction could only "
         f"guess. Give the corrector that read, read-only: {h.get('v2_refinement') or 'all misses fixed'}."),
    ]
    if joint:
        steps.append(("8  (optional) Two faults at once",
                      f"Open {stack.url(f'/runs/{joint.run_id}')}: two rings, joint cause.",
                      "When two faults mask each other, it finds the smallest set that has to be fixed."))
    if golden:
        steps.append((f"{len(steps) + 1}  (optional) A correct run",
                      f"Open {stack.url(f'/runs/{golden.run_id}')}: no blame.",
                      "And no culprit is invented when nothing is wrong."))
    steps.append(("Close", f"Back to {stack.url('/')}.",
                  "Observability shows what happened. CausalTrace proves which agent caused the failure, "
                  "names it, explains it and shows where to fix it, and we've measured how well it does."))
    return steps


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 4 milestone demo: 3 screens + evaluation numbers.")
    parser.add_argument("--dashboard-url", default="http://localhost:8080")
    parser.add_argument("--pause", action="store_true", help="wait for Enter between walk-through steps")
    parser.add_argument("--open", action="store_true", help="open the run list in the browser")
    parser.add_argument("--rehearse", action="store_true",
                        help="also run the live step on a spare run and check Screen 3 through the API")
    parser.add_argument("--numbers", action="store_true", help="only print the numbers to cite")
    parser.add_argument("--wait", type=float, default=60, help="seconds to wait for the stack")
    args = parser.parse_args(argv)

    h = headline()
    missing = [k for k, val in h.items() if val is None]
    card = numbers_card(h)
    if args.numbers:
        print("\n".join(card))
        return 1 if missing else 0

    stack = Stack(args.dashboard_url.rstrip("/"))
    prepared: list[Prepared] = []
    try:
        print(f"Checking the stack at {stack.dashboard} ...", flush=True)
        wait_for(f"{stack.api}/health", args.wait)
        print("\nPreparing the run list (create -> replay -> classify -> explain):", flush=True)
        for case in BACKGROUND:
            p = prepare(stack, case)
            if p is None:
                print(f"  SKIP  {case.name:<34} not in this database")
                continue
            prepared.append(p)
            print(f"  {'ok  ' if not p.problems else 'FAIL'}  {case.name:<34} {outcome(p)}", flush=True)
        if args.rehearse:
            started = time.monotonic()
            p = prepare(stack, HERO)
            p.problems += check_drilldown(stack, p.run_id, HERO.roots[0])
            prepared.append(p)
            print(f"  {'ok  ' if not p.problems else 'FAIL'}  {HERO.name:<34} {outcome(p)}   (rehearsal: live "
                  f"step + Screen 3, {time.monotonic() - started:.1f}s)", flush=True)
        hero = prepare(stack, HERO, replay=False)
        print(f"  {'ok  ' if not hero.problems else 'FAIL'}  {HERO.name:<34} {outcome(hero)}", flush=True)
    except SmokeFailure as exc:
        print(f"\nFAIL  {exc}", file=sys.stderr)
        return 2
    except DemoError as exc:
        print(f"\nERROR  {exc}", file=sys.stderr)
        return 2

    failures = [p for p in prepared + [hero] if p.problems]
    for p in failures:
        print(f"\n  {p.case.name}: {'; '.join(p.problems)}", file=sys.stderr)

    print(f"\nHero run (replay it live): {stack.url(f'/runs/{hero.run_id}')}\n")
    print("\n".join(card))
    print("\n" + "=" * 72 + "\nWALK-THROUGH\n" + "=" * 72)
    if args.open:
        webbrowser.open(stack.url("/"))
    for title, do, say in walkthrough(stack, hero, prepared, h):
        print(f"\n{title}\n  DO:  {do}\n  SAY: \"{say}\"", flush=True)
        if args.pause:
            try:
                input("  [Enter] next step ")
            except EOFError:
                pass

    if missing:
        print(f"\nThese numbers weren't found in {METRICS.name}: {', '.join(missing)}", file=sys.stderr)
    if failures:
        print(f"\n{len(failures)} prepared run(s) did not match their ground truth: see above.", file=sys.stderr)
    if failures or missing:
        return 1
    print(f"\nAll {len(prepared) + 1} prepared runs match their ground truth.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
