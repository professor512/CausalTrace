# CausalTrace — Bug Bash (CT-4.5.1)

**Goal:** break the dashboard and the API before the Phase 4 demo. Each person
takes one section and spends about 60–90 minutes trying to make it misbehave:
wrong numbers, crashes, confusing messages, slow screens, anything that would
embarrass us in a demo.

**Rules**
- Work on the Docker stack from a fresh `main`: `git pull`,
  `docker compose up -d --build`, `python scripts/smoke_stack.py` (expect
  `ALL 8 CHECKS PASSED`). Dashboard: http://localhost:8080. API docs:
  http://localhost:8000/docs (key header `X-API-Key`).
- File every problem as a GitHub issue with the **Bug report** template. One
  bug per issue, with steps to reproduce. Add the label `bug-bash`.
- Severity: **S1** wrong result or data loss · **S2** crash / blocked flow ·
  **S3** confusing or ugly · **S4** nit.
- Don't fix during the bash. We triage together afterwards: S1/S2 fixed
  before the demo, S3 if cheap, S4 logged.
- LLM checks use your own free Gemini key in `.env` (`GEMINI_API_KEY=…`,
  then `docker compose up -d`). Never paste keys into issues, screenshots or chat.

## Sections

### A. Screen 1 — run list (owner: ______)
- [ ] Filters: every combination of correctness, failure type and date
      range; a "from" date later than "to"; clearing filters; back/forward.
- [ ] Pagination at 0, 1, 25, 26 and 100+ runs (create runs with
      `python scripts/phase3_demo.py` or `POST /runs`).
- [ ] Deep links: paste a filtered URL in a new tab; invalid query params
      (`?limit=-1`, `?page=abc`).
- [ ] API down (`docker compose stop api`): the message and the hint, then
      recovery after `docker compose start api`.
- [ ] Narrow window (≤ 800 px) and zoom 200%: nothing overlaps or is cut off.

### B. Screen 2 — run detail, replay, explanation (owner: ______)
- [ ] Each built-in failure case: replay with the reference corrector; the
      root cause, blame %, failure type and flow bar agree with each other.
- [ ] A correct run (no failure): replay says there is nothing to blame.
- [ ] Double-click "Replay with fix"; navigate away mid-replay; replay twice
      and switch between batches.
- [ ] LLM corrector with a valid key; with an invalid key (expect 503
      "LLM unavailable", nothing saved); with `REPLAY_DEADLINE_S=5` in `.env`
      (expect 504, nothing saved).
- [ ] Explanation: template and LLM; LLM with a bad key (expect the template,
      with the fallback reason shown). Every claim matches the replay numbers.
- [ ] Keyboard only: select flow-bar nodes with Tab + Enter/Space.

### C. Screen 3 — agent drill-down (owner: ______)
- [ ] Every agent of a replayed run: input, original vs corrected output, the
      diff highlighting, "why the wrong output was picked".
- [ ] A run that was never replayed; a role that isn't in the run
      (`/runs/<id>/agents/judge`); a batch id that doesn't exist.
- [ ] Very long values (paste a 5,000-character query into `POST /runs`).
- [ ] Back link returns to Screen 2 with the same agent selected.

### D. API + Docker (owner: ______)
- [ ] Every endpoint without a key, with a wrong key, with an empty
      `API_KEYS` (expect 401 / 401 / 503).
- [ ] Malformed bodies: missing fields, wrong types, unknown failure type,
      `trials` = 0 / 100, unknown corrector or generator (expect 422 with a
      readable message, never 500).
- [ ] Unknown / malformed ids (`/runs/not-a-uuid`) → 404 or 422, not 500.
- [ ] `docker compose restart`: data survives; `docker compose down -v &&
      up -d`: a clean start reseeds the test cases.
- [ ] `docker compose logs`: no API key or Gemini key anywhere.

## Results (fill in after the bash)

| Section | Owner | Time spent | S1 | S2 | S3 | S4 | Issues |
|---|---|---|---:|---:|---:|---:|---|
| A. Screen 1 | | | | | | | |
| B. Screen 2 | | | | | | | |
| C. Screen 3 | | | | | | | |
| D. API + Docker | | | | | | | |

Before the bash: automated checks already cover the auth matrix
(`tests/test_security_api.py`), malformed traces and provider outages
(`tests/test_error_handling*.py`), large DAG layout (`dagLayout.test.js`) and
the stack end to end (`scripts/smoke_stack.py`). The bash is for what those
don't see: flows, wording, layout and surprises.
