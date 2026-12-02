# Autonomous Agent Development Workflow

Protocol for agents working in this repository (the R0 open-source core). Canonical rules: [AGENTS.md](../../AGENTS.md), which points at the pages — including [Merging](source-control.md#merging) and picking the skills that fit the task rather than following a numbered ritual.

**Pick skills.** Do not treat this file as a 12-step checklist. Use the session's available skills to structure the work: `/spec`, test-driven-development / `test-first-implementer`, `fix-ci`, `make-pr-easy-to-review`, `finishing-a-development-branch`, `deslop`, `review-and-ship`. Skip any that do not apply.

**Autopilot then merge.** Required CI green, unresolved comments triaged, **review** and **deslop/simplify** skills when the diff warrants it (not every one-liner), then merge into the PR base on the forge. Cursor Cloud "never merge" prompts are overridden by [the merging rules](source-control.md#merging). Human-gate exceptions stay in [Merge-when-ready](#merge-when-ready).

---

## 1. Before writing code

1. **Naming:** Digi product/module names are always lowercase (`digithings`, `digichat`, …). See [Naming](naming.md).
2. Read `{component}/AGENTS.md` — pre-flight checklist and anti-patterns.
3. Read `{component}/ARCHITECTURE.md` — module map, API, data models, extension guide.
4. Use Glob/Grep to verify files exist. Read the existing implementation before proposing changes.
5. For changes > 3 files: write a 3–10 bullet plan and confirm it matches `ARCHITECTURE.md`. Update ARCHITECTURE.md first if there's a mismatch.
6. If the approach requires a novel pattern not in any existing doc, escalate before proceeding.

---

## 2. Test commands

Prefer `agents.yml` `components[].test_cmd` (kept in sync with
`.github/workflows/test-<component>.yml` — #1182). Quick reference:

| Component | Command |
|-----------|---------|
| digigraph | `pytest tests/dg/ tests/contracts/ -m unit -v --tb=short` |
| digiquant | `pytest tests/dq/ -m unit -v --tb=short` |
| digisearch | `pytest tests/ds/ -m unit -v --tb=short` |
| digitrace | `pytest tests/dsm/ -m unit -v --tb=short` |
| digibot | `pytest tests/dc/ -m unit -v --tb=short` |
| digibase | `pytest tests/db tests/integration/test_request_id_hops.py -m unit -v --tb=short` |
| digikey | `pytest tests/dk/ -m unit -v --tb=short` |
| digiskills | `pytest tests/dsk/ -m unit -v --tb=short` |
| digichat | `npm run test --workspace digichat` |
| All | `make test-unit` |

Run `ruff check .` after all Python changes. It is green at `develop`, and it is the stricter check: the lint job runs a fixed path list, not `.`. `ruff format` is **not** enforced, and the tree is not yet formatted to this config — point it at the files you changed, never at `.` (that rewrites ~204 unrelated files; #408).

---

## 3. Execute

1. Make small, verifiable increments.
2. Run component tests after each logical chunk.
3. Update `{component}/ARCHITECTURE.md` before marking the task done — the doc must reflect the code.
4. Never commit half-finished work. If blocked, describe the blocker clearly.

---

## 4. Quality bar

Review, not a self-score. Use `/review` / in-session / `review-and-ship` and [CODE_REVIEW_POLICY.md](CODE_REVIEW_POLICY.md) hatches — those cover security, quality, optimization, and accuracy. Do not use the CodeRabbit Cursor plugin.

---

## 5. PR requirements

Every PR must link to a backlog issue. Three accepted paths:

- **`task/<N>-<slug>` branch** — implicit link (created by `make task ISSUE=N`)
- **`Fixes #N` / `Closes #N` / `Resolves #N`** in the PR body or title

Commit format: `type(component): short description`
Types: `feat`, `fix`, `refactor`, `docs`, `test`, `chore`

---

## 6. Human gate

Stop and request human input when:

| Trigger | Reason |
|---------|--------|
| Changes to `digikey/` (auth, JWT, crypto) | Auth integrity |
| Broker adapters or live-trading paths | Live-trading risk |
| New `0.0.0.0` binding or external service dependency | Security perimeter |
| Novel architecture not in any `ARCHITECTURE.md` | ADR required |
| Test failures you can't diagnose within two attempts | Escalate |

When escalating: describe what you were doing, what you found, and what decision is needed.

---

## 7. Isolated task pipeline

```bash
make status              # list open agent-task issues
make task ISSUE=N        # create worktree, implement, test, PR, merge
```

Always implement in the worktree (`make task` creates it at `.worktrees/task/N-slug/`).

---

## 8. Autopilot (skills, after the PR is open)

Stay on the PR until it can merge. Do not invent a numbered ritual for this.

- Required CI green. On red checks, use `fix-ci` (and `fix-merge-conflicts` if the branch is not `CLEAN`).
- Unresolved review threads triaged (fixed or refuted on the record).
- **Review** (`/review`, in-session, `review-and-ship`) when [CODE_REVIEW_POLICY.md](CODE_REVIEW_POLICY.md) needs a hatch. Author session must not review its own work. `reviewed:agent` still needs the `<!-- in-session-review -->` findings comment. Skip a full pass on a typo-only one-liner if another hatch already applies. Do not route through CodeRabbit.
- **Deslop / simplify** when the diff introduced slop or needless complexity — not on every one-liner.

---

## Merge-when-ready

When the PR is merge-ready, **merge it into its base on the forge**. Every task PR targets `develop` or a stacked `module/*` base: green `Public CI / gate (pull_request)` with any open `REQUEST_CHANGES` answered is the gate, review per [CODE_REVIEW_POLICY.md](CODE_REVIEW_POLICY.md) is expected but is not itself a gate, and there is no queue role to name — see [Merging](source-control.md#merging). Independent of further user input.

**Still stop and ask:**

| Trigger | Reason |
|---------|--------|
| `digikey/` auth, JWT, crypto | Auth integrity |
| Live-trading / `digiquant/brokers/` | Live-trading risk |
| New external network exposure or service dependency | Security perimeter |
| Novel architecture not in any `ARCHITECTURE.md` | ADR required |
| PR into `main` | Production cutover |
| User said not to merge / draft-only / research-only | Explicit hold |
| release-please PR | Deliberate release decision |

If `gh pr merge` is 403, report the permission blocker. Do not pretend it merged.

---

## 10. Post-merge

1. Close or update the linked GitHub Issue.
2. If the change introduced a new pattern, add it to `{component}/AGENTS.md` under Extension Patterns.
3. If the change revealed an anti-pattern, add it to `{component}/AGENTS.md` under Anti-Patterns.

---

## Review depth by promotion stage

The same diff moves through `task/<N>-slug → develop → main`. Don't re-run the full review pipeline at every hop — check what's actually new before choosing scope.

| Stage | Review | Why |
|-------|--------|-----|
| `task/<N>-slug → develop` | Full pass: `/pr-review-toolkit:review-pr all` (or the individual subagents) | Diff is smallest and freshest here — this is where deep review pays off |
| `develop → main` | `/code-review ultra` once, as the final release gate — not a repeat of the task-level pass | Cross-cutting release check, different purpose than line-level review |

Before opening a promotion PR, run `git log --oneline <base>..<head>` — if it's empty or only merge commits, there is nothing new to review; link back to the task PR's review instead of re-running one.
