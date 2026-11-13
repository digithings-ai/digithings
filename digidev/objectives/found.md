# Objective: found

**Goal:** a repo a fresh session can work in — a hub, the seats the mode needs, a gate it can run,
and one long-running session per project.

Read `digidev audit REPO` and accepted Profiles state first. **Found only creates files.** A target that already exists is Fix.

## Evidence

- `digidev audit REPO`: which instruction files exist, who owns them, and whether any came from the old
  kit.
- `digidev survey` for this repo: `markers` (the commands that are real), `harnesses` (the entry stubs
  to write), `worktrees`.
- One subagent returns: the test command that actually runs, where direction lives (`README`,
  `ROADMAP`, `docs/`), and the files nobody should touch. Do not guess any of the three.
- Which of those harnesses has subagents. If none does, say so: orchestrator mode falls back to
  manual threads with the same brief format.

## Ask
One question per turn, each with a default. Reuse accepted Profiles answers; ask only unresolved
facts or conflicts. A selected template is not authorization for Git or release actions.

- Working mode: one orchestrator session per project, or a thread per task? Default: orchestrator.
- What is the one command that tests this repo? Default: the test target the `Makefile` already has,
  else the package script, else "none yet" — and then never invent one.
- Where does finished work go? Default: a branch and a PR to the remote the repo already has.
- How does review happen today? Default: a fresh-context reviewer runs the gate before merge.
- Where does direction live? Default: the repo's `README` and `docs/`; if there is none, record "none"
  and invent nothing.
- What must not be touched? Default: every path `verify`'s `untouchable` probe lists, plus live state
  (databases, paid fixtures) the subagent found. The answer fills the hub's `DO_NOT_TOUCH` slot; with
  no answer the section is dropped, and `verify` then reports each unnamed vendored directory.
- Local Forgejo, or the PR flow on the existing host? Default: PR flow, because it needs nothing
  installed.

## May write

New files only, as `write` actions in one plan, showing total lines added:

- `AGENTS.md` — the hub: a trigger-worded pointer table, commands, non-negotiables, and this mode's
  sections only. Under 150 lines and under 10,000 bytes; both truncate silently above that.
- `docs/agents/*.md` — only the pages the hub points at, at most 100 lines each. A hub with no
  domain pages is a valid install.
- Seats for the mode, in the harness's own directory: orchestrator, worker, reviewer, scout, tester
  for orchestrator mode; worker, reviewer, scout for threads.
- Entry stubs for the harnesses survey found: `CLAUDE.md` holding `@AGENTS.md`, one Cursor rule
  pointer, nothing for Codex, which reads `AGENTS.md` natively.
- `.digidev/gate.py` — the gate, copied in, so a clone and CI run it with no kit installed.
- `.digidev/profile.yml` — non-secret facts only. The recorded answers live in `~/.digidev/answers.json`,
  and a literal secret here is a probe failure.
- One `review-gate` target appended to an existing `Makefile`. Refuse a name that already exists.
- `.agent-tmp/` and `.digidev/review.json` in `.gitignore` (baseline stays in `~/.digidev/baselines/`).

## Refuses

- Overwriting an existing file, even one line. That is Fix, and Fix shows a diff.
- An invented test command, vision, roadmap, priority or owner.
- A model id in portable instructions; seats take a capability tier. Private routing stays separate.
- A rule file with no gate, which would load on every turn forever.
- Committing, pushing, opening a PR, or installing software.
- Running unattended: an unattended run cannot ask the mode question, so it does not run Found.

## Consent

One dry-run diffstat for the whole install: one line per new file with its added lines, and the total
lines added to what loads every session. The hub and the pages it points at go in one plan, so no
pointer dangles. That diffstat in your message is the consent.

## Done when

All three, or it is applied, not finished:

1. `digidev verify REPO` exits 0.
2. Gate mutation: plant an unresolved `high` finding and the gate exits non-zero, remove it and it
   exits 0. Both codes pasted in the report.
3. Cold read: a fresh session given only `AGENTS.md` answers the five questions correctly — the test
   command verbatim, where work goes, how review happens, where direction lives, what not to touch.
   Grade against the answers recorded in `~/.digidev/answers.json`, not from memory, and record the
   test command first as an `answer` action in the plan: `task: answer`, name `test_command`.
