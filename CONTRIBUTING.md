# CausalTrace — Contributing & Git Workflow Guide

This document is the single reference for how we branch, commit, review, and
merge code on this project. It covers **one-time setup** (do this once, as a
team, right after the repo is created) and **day-to-day usage** (what every
person does for every task, every day).

Read this once fully before your first PR. After that, use it as a lookup —
the Quick Reference at the bottom is all you'll need most days.

---

## Part 1 — One-Time Setup

*Do this once, right after `CT-0.2.1` (repo created). One person can do the
GitHub settings; everyone should read through it so they understand why the
rules exist.*

### 1.1 Branch protection on `main`

On GitHub: **Settings → Branches → Add branch protection rule**

- Branch name pattern: `main`
- ✅ **Require a pull request before merging**
  - ✅ Require approvals — set to **1**
  - ✅ Dismiss stale pull request approvals when new commits are pushed
- ✅ **Require status checks to pass before merging**
  - (Check the boxes for lint/test workflows once `CT-0.2.7` CI is live —
    you can come back and enable this after CI exists, don't block on it now)
  - ✅ Require branches to be up to date before merging
- ✅ **Do not allow bypassing the above settings** (applies rules to admins too — recommended for a small trusted team, prevents "just this once" habits)
- ❌ Allow force pushes — leave **unchecked**
- ❌ Allow deletions — leave **unchecked**

Click **Create** (or **Save changes**).

### 1.2 Repo-level settings

**Settings → General → Pull Requests:**
- ✅ Allow squash merging → set as default
- ❌ Allow merge commits — uncheck (keeps history clean)
- ❌ Allow rebase merging — uncheck (optional, but squash-only avoids confusion)
- ✅ Automatically delete head branches (auto-cleans merged feature branches)

### 1.3 Add a PR template

Create this file in the repo so every PR starts with the same structure:

**File: `.github/pull_request_template.md`**

```markdown
## Task
Closes CT-X.X.X

## What changed
<!-- 1-3 sentences: what this PR does -->

## How to test
<!-- steps a reviewer can follow to verify it works -->

## Checklist
- [ ] Tests added/updated (if applicable)
- [ ] Schedule doc task status updated
- [ ] No secrets/API keys committed
```

### 1.4 Team agreements (decide once, write down here)

Fill these in as a team and keep this section updated:

- **Review turnaround expectation:** _e.g. within 24 hours on weekdays_
- **Who can approve PRs:** _e.g. any of the other 3 teammates_
- **What blocks a merge:** _failing CI, unresolved review comments, missing task-doc update_

---

## Part 2 — Day-to-Day Usage

*This is what you do for every single task, from `CT-1.1.1` onward.*

### 2.1 Branch naming convention

```
<type>/<task-id>-<short-description>
```

**Types:**
| Type | Use for |
|---|---|
| `feature/` | New functionality (most tasks) |
| `fix/` | Bug fixes |
| `docs/` | Documentation-only changes |
| `chore/` | Tooling, config, dependencies, CI |
| `refactor/` | Code restructuring, no behavior change |

**Examples:**
```
feature/CT-1.2.1-instrumentation-interface
fix/CT-3.1.5-classifier-eval-bug
docs/CT-0.3.9-lit-review-doc
chore/CT-0.2.7-ci-pipeline
```

Keep the description short (3-5 words). The task ID is what matters — it's
how PRs, commits, and the schedule doc all stay linked.

### 2.2 Full workflow, step by step

**Step 1 — Start from an up-to-date `main`**
```bash
git checkout main
git pull origin main
```

**Step 2 — Create your branch**
```bash
git checkout -b feature/CT-1.2.1-instrumentation-interface
```

**Step 3 — Work, committing as you go**

Use this commit message format:
```
[CT-1.2.1] Short imperative description

Optional longer explanation if needed.
```
Examples:
```
git commit -m "[CT-1.2.1] Add decorator-based instrumentation wrapper"
git commit -m "[CT-1.2.1] Capture latency and token usage per call"
```
Commit often — small, logical commits are easier to review than one giant
commit at the end. They all get squashed into one on merge anyway, so don't
worry about a "messy" history on your own branch.

**Step 4 — Push your branch**
```bash
git push -u origin feature/CT-1.2.1-instrumentation-interface
```

**Step 5 — Open a PR**

- Title format: `[CT-1.2.1] Design instrumentation interface`
- Use the PR template (auto-filled from Part 1.3)
- Fill in `Closes CT-1.2.1` in the template — this is just a readable
  reference to the task ID; it does not auto-close anything since tasks live
  in the schedule doc, not GitHub Issues
- If it's not ready for review yet, open it as a **Draft PR** so teammates
  can see progress — convert to "Ready for review" when done

**Step 6 — Get it reviewed**
- Tag a teammate for review (or post in your async channel from `CT-0.1.3`)
- Respond to comments with either a fix commit or a reply — don't leave
  comments unaddressed
- Once you have 1 approval and checks pass, you (or the reviewer) can merge

**Step 7 — Merge**
- Use **Squash and merge** (should be the default button per 1.2)
- Edit the squash commit message if needed to keep it clean:
  `[CT-1.2.1] Design instrumentation interface (#12)`
- Branch auto-deletes after merge (per 1.2 setting)

**Step 8 — Update the schedule doc**
- Open `CausalTrace_Project_Schedule.md`
- Change `[ ]` to `[x]` for the task
- Update `Status:` to `Done`
- Fill in `Owner:` and a one-line `Notes:` (e.g. link to the PR)
- Commit this directly to `main` via a tiny `docs/` PR, or bundle it into
  the same PR if it's a one-person task — team preference, just be consistent

**Step 9 — Sync back locally and start the next task**
```bash
git checkout main
git pull origin main
git checkout -b feature/CT-1.2.2-next-task
```

### 2.3 Keeping your branch up to date (if `main` moves while you work)

If your branch is open for a while and `main` gets new merges:
```bash
git checkout feature/CT-1.2.1-instrumentation-interface
git fetch origin
git merge origin/main
# resolve any conflicts, commit, push
```
(`git rebase origin/main` also works if the team prefers rebasing — pick one
approach and stick with it to avoid confusion. Merge is the simpler default
for a 4-person team.)

### 2.4 What to do when review comments come in

```bash
# make the requested changes, then:
git add .
git commit -m "[CT-1.2.1] Address review feedback: handle empty input case"
git push
```
The PR updates automatically. Don't force-push over review history unless
you know why you're doing it (e.g. squashing WIP commits before merge is
fine; rewriting history a reviewer already commented on is confusing).

---

## Part 3 — Common Situations

**"I need to fix something urgent directly on `main`"**
You can't — `main` is protected. Branch protection has no bypass, even for
urgent fixes, by design (see 1.1). Create `fix/CT-x.x.x-description`, PR it,
get the 1 approval, merge. This is intentional — it keeps `main` reliable and
avoids the "just this once" habit that erodes the whole process.

**"Two of us are working on related tasks and keep conflicting"**
Talk before you start — split the work at a clearer boundary, or one person
finishes and merges first so the second branches from the updated `main`.

**"My PR has merge conflicts"**
Follow 2.3 (merge `main` into your branch), resolve conflicts locally, push.
GitHub will show the PR as mergeable again.

**"I accidentally committed a `.env` file / API key"**
Stop — don't just delete it in a new commit, it's still in history.
1. Remove it: `git rm --cached .env`
2. Add it to `.gitignore` (should already be there — see repo `.gitignore`)
3. If it was pushed to `main` already, **rotate the key immediately** and
   flag it in the team channel — treat this as urgent regardless of branch
   protection rules.

**"CI is failing but I don't understand why"**
Check the Actions tab on the PR for the failing step's log. If it's flaky
(not caused by your change), re-run it before assuming your code is broken.

---

## Quick Reference

```bash
# Start a new task
git checkout main && git pull origin main
git checkout -b feature/CT-X.X.X-short-desc

# Work + commit
git add .
git commit -m "[CT-X.X.X] What you did"

# Push + PR
git push -u origin feature/CT-X.X.X-short-desc
# → open PR on GitHub, title: [CT-X.X.X] Task description
# → get 1 approval → Squash and merge

# After merge
git checkout main && git pull origin main
# → update schedule doc: [x], Status: Done, Owner, Notes
```

| Branch type | Prefix |
|---|---|
| New feature | `feature/` |
| Bug fix | `fix/` |
| Docs only | `docs/` |
| Tooling/config | `chore/` |
| Restructuring | `refactor/` |

**Golden rules:**
1. Never commit directly to `main`.
2. Every branch and PR title references a task ID.
3. Squash merge only — keep `main` history clean.
4. Update the schedule doc as part of finishing a task, not later.
