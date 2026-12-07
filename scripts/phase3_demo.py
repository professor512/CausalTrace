"""
CT-3.7.1 — Phase 3 milestone demo: the full flow in the dashboard.

    run list -> trace detail -> coloured DAG -> root-cause explanation -> replay with fix

The demo itself happens in the browser; this script sets it up and keeps
the presenter on track:

  1. checks the stack is up (docker compose up -d --build --wait);
  2. creates a realistic run list: a correct run and one run per failure
     type, each replayed (reference corrector) and explained (template), and
     checks every verdict, root cause and failure type against the case's
     ground truth;
  3. creates the *hero* run (stale retrieval), deliberately NOT replayed, so
     the audience watches "Replay with fix" happen live;
  4. prints the walk-through: what to open, click and say at each step
     (--pause waits for Enter between steps, --open opens the browser).

It talks to the stack through the dashboard (http://localhost:8080/api),
whose nginx adds the API key, so no key or venv is needed (stdlib only).

Usage (repo root):
    python scripts/phase3_demo.py --open --pause     # prepare + guided walk-through
    python scripts/phase3_demo.py --rehearse         # also run the live step via the API once, on a spare run
    python scripts/phase3_demo.py --hero-only        # just one more un-replayed hero run (to repeat the demo)

Exit code: 0 if every prepared run matches its ground truth, 1 if one does
not, 2 if the stack is unreachable or returns an error.
"""
from __future__ import annotations

import argparse
import sys
import time
import webbrowser
from dataclasses import dataclass, field
from typing import Optional

try:  # run as a script (scripts/ on sys.path) or imported as scripts.phase3_demo (tests)
    from smoke_stack import SmokeFailure, json_of, request, wait_for
except ImportError:  # pragma: no cover
    from scripts.smoke_stack import SmokeFailure, json_of, request, wait_for


@dataclass(frozen=True)
class DemoCase:
    name: str
    verdict: str
    roots: tuple[str, ...] = ()
    failure_type: Optional[str] = None
    blurb: str = ""
    optional: bool = False  # not one of the 9 seed cases; skipped if the DB doesn't have it


HERO = DemoCase(
    "injected-stale-retrieval-1", "root_cause", ("retriever",), "stale_retrieval",
    "electronics bought 20 days ago; the retriever returns the 30-day policy instead of the 14-day one",
)
BACKGROUND = (
    DemoCase("golden-3", "not_failed", (), None, "same question, nothing injected: the answer is right"),
    DemoCase("injected-hallucinated-tool-arg-1", "root_cause", ("tool_caller",), "hallucinated_tool_arg",
             "the tool caller looks up order #1099 instead of #1042"),
    DemoCase("injected-schema-mismatch-1", "root_cause", ("tool_caller",), "schema_mismatch",
             "the tool caller sends the amount as '49.99 dollars'"),
    DemoCase("injected-context-truncation-1", "root_cause", ("critic",), "context_truncation",
             "the critic loses the order date and status"),
    DemoCase("injected-multi-fault-1", "joint_cause", ("retriever", "critic"), None,
             "two faults that mask each other", optional=True),
)


class DemoError(Exception):
    """The stack answered with an error (exit code 2)."""


@dataclass
class Prepared:
    case: DemoCase
    run_id: str
    verdict: Optional[str] = None
    roots: list[str] = field(default_factory=list)
    failure_type: Optional[str] = None
    explanation: Optional[str] = None
    problems: list[str] = field(default_factory=list)


class Stack:
    def __init__(self, dashboard: str):
        self.dashboard = dashboard
        self.api = f"{dashboard}/api"

    def post(self, path: str, body: dict, timeout: float = 600) -> tuple[int, dict | str]:
        status, _, text = request("POST", f"{self.api}{path}", body, timeout=timeout)
        if status in (200, 201):
            return status, json_of(text, f"POST {path}")
        return status, text

    def create_run(self, case: str) -> Optional[dict]:
        """None if the database has no such test case."""
        status, body = self.post("/runs", {"test_case_name": case}, timeout=120)
        if status == 201:
            return body
        if status == 422 and "unknown test_case_name" in str(body):
            return None
        raise DemoError(f"POST /runs ({case}) -> {status}: {str(body)[:300]}")

    def replay(self, run_id: str) -> dict:
        status, body = self.post(f"/runs/{run_id}/replay", {"corrector": "reference"})
        if status != 201:
            raise DemoError(f"POST /runs/{run_id}/replay -> {status}: {str(body)[:300]}")
        return body

    def explain(self, run_id: str, batch_id: str) -> dict:
        status, body = self.post(f"/runs/{run_id}/explain",
                                 {"replay_batch_id": batch_id, "generator": "template"}, timeout=120)
        if status != 201:
            raise DemoError(f"POST /runs/{run_id}/explain -> {status}: {str(body)[:300]}")
        return body

    def url(self, path: str = "") -> str:
        return f"{self.dashboard}{path}"


def check(case: DemoCase, batch: dict) -> list[str]:
    problems = []
    if batch.get("verdict") != case.verdict:
        problems.append(f"verdict {batch.get('verdict')!r}, expected {case.verdict!r}")
    if sorted(batch.get("root_causes") or []) != sorted(case.roots):
        problems.append(f"root causes {batch.get('root_causes')}, expected {list(case.roots)}")
    if case.failure_type and batch.get("failure_type") != case.failure_type:
        problems.append(f"failure type {batch.get('failure_type')!r}, expected {case.failure_type!r}")
    return problems


def prepare(stack: Stack, case: DemoCase, replay: bool = True) -> Optional[Prepared]:
    run = stack.create_run(case.name)
    if run is None:
        if case.optional:
            return None
        raise DemoError(f"test case {case.name!r} is not in the database (were the cases seeded?)")
    prepared = Prepared(case, run["run_id"])
    if not replay:
        if run.get("is_correct") is not False:
            prepared.problems.append(f"the run should be wrong before the replay (is_correct={run.get('is_correct')})")
        return prepared
    batch = stack.replay(prepared.run_id)
    prepared.verdict, prepared.roots = batch.get("verdict"), list(batch.get("root_causes") or [])
    prepared.failure_type = batch.get("failure_type")
    prepared.problems = check(case, batch)
    prepared.explanation = stack.explain(prepared.run_id, batch["replay_batch_id"]).get("text")
    return prepared


def outcome(p: Prepared) -> str:
    if p.verdict is None:
        return "not replayed (for the live step)"
    roots = " + ".join(p.roots) if p.roots else "-"
    return f"{p.verdict:<11} {roots:<18} {p.failure_type or '-'}"


def walkthrough(stack: Stack, hero: Prepared, others: list[Prepared]) -> list[tuple[str, str, str]]:
    """(title, do, say) per step."""
    joint = next((p for p in others if p.case.verdict == "joint_cause"), None)
    golden = next((p for p in others if p.case.verdict == "not_failed"), None)
    steps = [
        ("1  Run list (Screen 1)",
         f"Open {stack.url('/')}. Point at the 'Wrong answer' / 'Correct answer' pills and the test case "
         "column. Click Outcome: Wrong, then All again.",
         "Every run of the agent pipeline is recorded: each agent's input, output and timing. "
         "Some answers are right, some are wrong, and nothing in the logs says why."),
        ("2  A failed run (Screen 2, before the replay)",
         f"Click the newest stale-retrieval run, or open {stack.url(f'/runs/{hero.run_id}')}. "
         "The agents are laid out left to right, all gray: 'not replayed'.",
         "A customer asks whether headphones bought 20 days ago can be returned. The answer says "
         "yes; the right answer is no. One agent was secretly corrupted, and the system isn't told which."),
        ("3  Replay with fix (live)",
         "Leave the corrector on Reference and click 'Replay with fix'. Wait a second or two.",
         "CausalTrace now corrects each agent in turn, re-runs everything downstream in a sandbox "
         "and checks whether the final answer becomes right."),
        ("4  The coloured DAG",
         "The retriever turns dark red at 100% with the ROOT CAUSE ring; the others stay gray at 0%. "
         "'Stale retrieval' sits under it. Open 'Show as table'.",
         "Only fixing the retriever turns the answer right, so it carries all of the blame. "
         "The classifier then names the kind of failure: stale retrieval."),
        ("5  Root-cause explanation",
         "Point at the card: final answer vs the answer after correcting the retriever. Click "
         "'Use template (no LLM)' (or 'Generate explanation' if GEMINI_API_KEY is set), then open Evidence.",
         "The explanation is generated only from the replay results, and every sentence cites the facts "
         "it uses. Nothing here is guessed from the logs."),
        ("6  Drill into the agent (Screen 3)",
         "Click 'See why the retriever failed ->'. Point at 'Wrong document retrieved' and its evidence, "
         "the actual vs corrected output, then click 'Trace downstream effect' and 'Suggest a fix'. Back.",
         "From the verdict you go straight to the evidence: the electronics policy matches the query better "
         "but the 30-day one was returned, and you can watch the corrected document flip the critic's "
         "decision and the final answer."),
    ]
    if joint:
        steps.append((
            "7  (optional) Two faults at once",
            f"Open {stack.url(f'/runs/{joint.run_id}')}: two rings, 'Joint cause: retriever + critic'.",
            "When two faults mask each other, fixing either alone isn't enough; CausalTrace finds the "
            "smallest set that is."))
    if golden:
        steps.append((
            f"{len(steps) + 1}  (optional) A correct run",
            f"Open {stack.url(f'/runs/{golden.run_id}')}: green 'The final answer was correct', no blame.",
            "And it doesn't invent a culprit when nothing is wrong: no false positives on correct runs."))
    steps.append((
        "Close",
        f"Back to {stack.url('/')}.",
        "Logs tell you what happened. CausalTrace proves which agent caused the failure, names the kind "
        "of failure and explains it, from one click in the dashboard."))
    return steps


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 3 milestone demo: prepare runs and walk through the dashboard.")
    parser.add_argument("--dashboard-url", default="http://localhost:8080")
    parser.add_argument("--pause", action="store_true", help="wait for Enter between walk-through steps")
    parser.add_argument("--open", action="store_true", help="open the run list in the browser")
    parser.add_argument("--rehearse", action="store_true",
                        help="also replay + explain a spare hero run through the API (the live step, checked)")
    parser.add_argument("--hero-only", action="store_true", help="only create one more un-replayed hero run")
    parser.add_argument("--wait", type=float, default=60, help="seconds to wait for the stack")
    args = parser.parse_args(argv)
    stack = Stack(args.dashboard_url.rstrip("/"))

    try:
        print(f"Checking the stack at {stack.dashboard} ...", flush=True)
        wait_for(f"{stack.api}/health", args.wait)

        prepared: list[Prepared] = []
        if not args.hero_only:
            print("\nPreparing the run list (create -> replay -> classify -> explain):", flush=True)
            for case in BACKGROUND:
                p = prepare(stack, case)
                if p is None:
                    print(f"  SKIP  {case.name:<34} not in this database "
                          "(once: python scripts/phase2_validation.py --db --include-multi)")
                    continue
                prepared.append(p)
                mark = "ok  " if not p.problems else "FAIL"
                print(f"  {mark}  {case.name:<34} {outcome(p)}", flush=True)
            if args.rehearse:
                started = time.monotonic()
                p = prepare(stack, HERO)
                prepared.append(p)
                mark = "ok  " if not p.problems else "FAIL"
                print(f"  {mark}  {HERO.name:<34} {outcome(p)}   (rehearsal of the live step, "
                      f"{time.monotonic() - started:.1f}s)", flush=True)

        hero = prepare(stack, HERO, replay=False)
        print(f"  ok    {HERO.name:<34} {outcome(hero)}" if not hero.problems
              else f"  FAIL  {HERO.name:<34} {'; '.join(hero.problems)}", flush=True)
    except SmokeFailure as exc:
        print(f"\nFAIL  {exc}", file=sys.stderr)
        return 2
    except DemoError as exc:
        print(f"\nERROR  {exc}", file=sys.stderr)
        return 2

    failures = [p for p in prepared + [hero] if p.problems]
    for p in failures:
        print(f"\n  {p.case.name}: {'; '.join(p.problems)}", file=sys.stderr)

    print(f"\nHero run (replay it live): {stack.url(f'/runs/{hero.run_id}')}")
    if args.hero_only:
        return 1 if failures else 0

    print("\n" + "=" * 72 + "\nWALK-THROUGH\n" + "=" * 72)
    if args.open:
        webbrowser.open(stack.url("/"))
    for title, do, say in walkthrough(stack, hero, prepared):
        print(f"\n{title}\n  DO:  {do}\n  SAY: \"{say}\"", flush=True)
        if args.pause:
            try:
                input("  [Enter] next step ")
            except EOFError:
                pass

    if failures:
        print(f"\n{len(failures)} prepared run(s) did not match their ground truth: see above.", file=sys.stderr)
        return 1
    print(f"\nAll {len(prepared) + 1} prepared runs match their ground truth.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
