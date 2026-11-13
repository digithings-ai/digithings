<!-- EXAMPLE — the mode-independent half of a hub. Paste at the top of <repo>/AGENTS.md, then one mode file below it. -->
# AGENTS.md — {{PROJECT}}

Rules for coding agents in this repository. Each page below loads only when its row applies.

## Where the detail lives

| Topic | File | Read it when |
|---|---|---|
| Seats and delegation | `docs/agents/seats.md` | handing work to another agent |
| Keeping instructions cheap | `docs/agents/context.md` | editing an instruction file |
| Code quality and done-ness | `docs/agents/quality.md` | writing code |
| Review and findings | `docs/agents/review.md` | reviewing or being reviewed |
| Branches, CI, merging | `docs/agents/source-control.md` | landing anything |
| Vision and fit | `docs/agents/vision.md` | proposing a feature |

## Commands

- Full suite: `{{TEST_CMD}}`
- One test: `{{SINGLE_TEST_CMD}}`
- Lint: `{{LINT_CMD}}`

## Seats

`orchestrator` plans and integrates, `worker` makes one bounded change, `reviewer` is a fresh
reader, `scout` reads widely, `tester` writes the failing test. A seat names a capability tier.

## Non-negotiable

- **No secrets in the repository** — not in code, config, logs or a commit message.
- **Changes reach `{{MAIN_BRANCH}}` through a reviewed PR**, never a direct push; never approve your own.
- **Scratch output goes in `.agent-tmp/`**, never the repository root; `.gitignore` excludes it.
- **No dependency without asking.** A dependency is a decision.
- **`python3 .digidev/gate.py .` passes before a change is ready** — see `docs/agents/review.md`.

## Do not touch

- {{DO_NOT_TOUCH}} — never edit, regenerate, delete or commit these. Ask first.

## Act, or stop and ask

Act and report for anything a revert can undo. Stop before spending money, touching credentials,
sending to a real person, publishing, deleting data, merging to a protected branch, or adding a
dependency. Ask on a **question card** (options + `(recommended)` default); recap, then next-step
card — not a wall of text. Land complete, or abandon with a clean tree: no stub or half-built branch.
