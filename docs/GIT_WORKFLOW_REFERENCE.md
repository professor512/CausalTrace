# CausalTrace — Git Workflow Quick Reference (Windows/PowerShell)

A single soup-to-nuts walkthrough of doing one task, start to finish, with
every command and every GitHub click. Worked example uses `CT-0.2.4`
(Python env setup) — swap in your own task ID and files.

Full policy/rules live in `CONTRIBUTING.md`. This doc is the "just show me
the commands" version.

---

## 0. One-time check (only the first time you ever clone)

```powershell
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
```

---

## 1. Start from an up-to-date `main`

```powershell
git checkout main
git pull origin main
```
**What this does:** switches to the `main` branch and pulls any changes
teammates merged since you last looked. Always do this before starting new
work — starting from a stale `main` is the #1 cause of annoying merge
conflicts later.

---

## 2. Create your branch

Naming pattern: `<type>/<task-id>-<short-description>`

| Type | Use for |
|---|---|
| `feature/` | New functionality |
| `fix/` | Bug fixes |
| `docs/` | Documentation only |
| `chore/` | Tooling, config, deps, CI |
| `refactor/` | Restructuring, no behavior change |

**Example:**
```powershell
git checkout -b chore/CT-0.2.4-python-env-setup
```

---

## 3. Do the actual work

(Write code, add files, edit files — whatever the task needs.)

**Example for CT-0.2.4:** created `requirements.txt`, `requirements-dev.txt`,
`setup_env.sh`, `setup_env.ps1`, `.python-version`, updated `README.md` and
`.gitignore`.

---

## 4. Check what changed

```powershell
git status
```
Read this output carefully — it lists every new/modified file. Make sure
nothing unexpected is in there (especially `venv/`, `.env`, or anything
with secrets — those should be caught by `.gitignore`, but double-check).

---

## 5. Stage your files

Be explicit rather than `git add .` when you can — safer, avoids
accidentally staging something unrelated:

```powershell
git add requirements.txt requirements-dev.txt setup_env.sh setup_env.ps1 .python-version .gitignore README.md
```

Confirm what's staged:
```powershell
git status
```
Staged files show in green. Unstaged/untracked show in red.

---

## 6. Commit

Message format: `[CT-X.X.X] Short imperative description`

```powershell
git commit -m "[CT-0.2.4] Add pinned Python env (venv, requirements, setup scripts)"
```

**Tip:** commit often in small logical chunks if a task takes multiple
sessions — they all get squashed into one commit at merge time anyway, so
don't worry about a "messy" history on your own branch.

---

## 7. Push your branch

```powershell
git push -u origin chore/CT-0.2.4-python-env-setup
```
The `-u` only matters the first push on this branch — after that, plain
`git push` works.

---

## 8. Open the PR on GitHub

1. Go to your repo in a browser.
2. Click the yellow **"Compare & pull request"** banner (or **Pull
   requests** tab → **New pull request** → pick your branch).
3. Confirm **base: main ← compare: your-branch-name**.
4. **Title:**
   ```
   [CT-0.2.4] Python environment setup
   ```
5. **Description** (fills from your PR template if set up):
   ```markdown
   ## Task
   Closes CT-0.2.4

   ## What changed
   Added pinned Python venv setup — requirements.txt, requirements-dev.txt,
   setup_env.sh (macOS/Linux) and setup_env.ps1 (Windows), plus README
   instructions for both platforms.

   ## How to test
   1. Run `.\venv\Scripts\Activate.ps1` (Windows) or `source venv/bin/activate` (Mac/Linux)
   2. Run `pytest` — should run with no errors
   3. Run `pip list` — confirm fastapi, langchain, networkx, sqlalchemy, psycopg2-binary are installed

   ## Checklist
   - [x] Tests added/updated (if applicable)
   - [x] Schedule doc task status updated
   - [x] No secrets/API keys committed
   ```
6. Right sidebar → **Reviewers** → pick a teammate.
7. Click green **"Create pull request."**

---

## 9. Reviewer's steps (not you — for reference)

1. Opens the PR → **"Files changed"** tab to see the diff.
2. Optionally pulls your branch locally and runs your "How to test" steps.
3. Leaves inline comments if something needs fixing.
4. Clicks **"Review changes"** (top-right) → picks **Approve**, **Comment**,
   or **Request changes** → **"Submit review."**

**If they request changes:**
```powershell
# fix the issue, then:
git add .
git commit -m "[CT-0.2.4] Address review feedback: <what you fixed>"
git push
```
PR updates automatically — no need to open a new one.

---

## 10. Merge (once approved)

1. On the PR page, click **"Squash and merge."**
2. Edit the squash commit message if needed:
   ```
   [CT-0.2.4] Python environment setup (#3)
   ```
3. Click **"Confirm squash and merge."**
4. Branch auto-deletes on GitHub (per repo settings).

---

## 11. Sync back locally and clean up

```powershell
git checkout main
git pull origin main
git branch -d chore/CT-0.2.4-python-env-setup
```
The last command deletes your local copy of the now-merged branch. Git
refuses if it wasn't actually merged, so it's safe to run.

---

## 12. Update the schedule doc

Open `CausalTrace_Project_Schedule.md`, find your task, flip the box and
status:

```markdown
- [x] `CT-0.2.4` Python environment setup (venv/poetry), pin base dependencies...
  Status: Done | Owner: KJ | Notes: venv + pinned reqs, PR #3
```

Commit this as its own tiny PR, or bundle it into the same PR — team
preference, just be consistent. If doing it separately:
```powershell
git checkout -b docs/CT-0.2.4-schedule-update
git add CausalTrace_Project_Schedule.md
git commit -m "[CT-0.2.4] Mark task done in schedule doc"
git push -u origin docs/CT-0.2.4-schedule-update
# → open PR, get approval, squash and merge, pull main again
```

---

## 13. Start the next task

```powershell
git checkout main
git pull origin main
git checkout -b feature/CT-0.2.5-node-react-env-setup
```
...and repeat from step 3.

---

## Full command list (copy-paste block, no explanations)

```powershell
git checkout main
git pull origin main
git checkout -b <type>/<CT-X.X.X>-short-desc

# ...do the work...

git status
git add <files>
git commit -m "[CT-X.X.X] What you did"
git push -u origin <type>/<CT-X.X.X>-short-desc

# → open PR on GitHub, get approval, squash and merge

git checkout main
git pull origin main
git branch -d <type>/<CT-X.X.X>-short-desc

# → update CausalTrace_Project_Schedule.md, commit/PR that too
```

---

## Common troubleshooting

**"My branch has merge conflicts with main"**
```powershell
git checkout <your-branch>
git fetch origin
git merge origin/main
# resolve conflicts in the flagged files, then:
git add .
git commit
git push
```

**"I need to undo my last commit (not pushed yet)"**
```powershell
git reset --soft HEAD~1   # keeps your changes, undoes the commit
```

**"I committed a secret/API key"**
```powershell
git rm --cached .env
```
Add it to `.gitignore`, and if it was already pushed to `main`, **rotate
the key immediately** and flag it to the team — this is urgent regardless
of branch protection.

**"PowerShell won't run `.ps1` scripts"**
```powershell
Unblock-File -Path .\path\to\script.ps1
# or, one-time policy fix:
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force
```
