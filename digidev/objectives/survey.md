# Objective: survey

**Goal:** know what is on the machine before you touch any of it. `digidev survey` reports facts and
no verdicts; the verdict is yours, spoken aloud to the developer.

## Evidence

- `digidev survey ROOT`: `repos[]` with `path, name, branch, remote, last_commit, dirty_files,
  ahead, behind, markers, harnesses, worktrees, dependents`, plus `duplicates[]`,
  `orphan_worktrees[]`, `scratch[]` and `totals`.
- `markers` say what kind of project it is: `package.json`, `pyproject.toml`, `go.mod`, `Cargo.toml`,
  `Gemfile`, `Makefile`, and any instruction file. `harnesses` say which agents have been used here:
  `.claude`, `.cursor`, `.opencode`, `.codex`, `.grok`, and Google Antigravity's `.agents`, `.agent`,
  `_agents`, `_agent` roots and user-level config root.
- For every repo you will act on, **dispatch a subagent** (do not deep-read in the digidev session).
  It reads `README`, the entry point and the test command, and returns four things only: what the
  project is, how it is tested, the exact test command, and whether that command runs today.
- `dirty_files` and `ahead` are unfinished work. A repo with either is never tidied until it is
  accounted for.
- `sizes` costs seconds per repo and is off by default. Turn it on only when scratch size decides
  something.

## Ask

- Is this the right root, or are there repos outside it? Default: `~/Code`, plus the repos found.
- Are any of these repos ones you have stopped working on? Default: keep every repo with a remote and
  a commit in the last 180 days, list the rest, touch none of them.
- Do you want sizes counted? Default: no, unless scratch is the problem.

## May write

Nothing. Survey is read-only: no action, no plan, no file.

## Refuses

- Labels. "This repo is dead" is a judgement: report `last_commit` and let the developer decide.
- Inferring the working mode. It is asked in Found, never guessed from the tree.
- Walking `node_modules`, `.venv`, `dist` or `target` and reporting the result as a fact about the
  code.
- Reporting a file count as exact when the walk hit the 20,000-file cap. It is a floor, and is
  reported as one.

## Consent

None needed: survey is read-only, so there is nothing to consent to.

## Done when

- The developer confirms the repo list is complete and the dormant ones are the right ones.
- Every repo in scope has the subagent's four facts, including the test command, and a note saying
  whether it runs.
- Re-running `digidev survey` prints the same repo count. A difference is unexplained and blocks the
  run until it is explained.
