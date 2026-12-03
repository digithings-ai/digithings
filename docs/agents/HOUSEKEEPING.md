# Housekeeping — Scheduled Automation Index

Scheduled automation owns all the repo's housekeeping. Every item here runs
on a cron, event, or reaction — no human trigger required. This document is
the single index of what's covered, so gaps get noticed.

Label simplification 2026-09 (#3533): the `exec:*`, `risk:*`, `type:*`,
`pipeline:*`, `phase:*`, `needs-human*`, `maintenance`, and `housekeeping`
labels are deleted. Dispatch fires on the `agent-task` label with the tier from
`tiers` in `scripts/project_routing.json` (everything cursor-tier except
digikey). Automation-created issues carry `agent-task` + `component:root` +
`priority:*`. Dedup is by title search or body marker, never by label.

Source: `.github/workflows/` — see `docs/agents/EXECUTION_TIERS.md` for
the broader delegation framework. The board-routing and agent-dispatch
workflows (`project-route-issues.yml`, `project-status.yml`, `agent-claude*.yml`,
`agent-cursor-dispatch.yml`, `agent-dispatch-replay.yml`, `agent-pr-auto*.yml`,
`agent-ci-failure-triage.yml`) were deleted on 2026-10-01 in #4919, so their rows
are gone from the tables below.

**Not every table below describes automation in this repository.** Only two
workflows are tracked here (`.github/workflows/public-ci.yml` and
`.forgejo/workflows/public-ci-light.yml`); the Workflow health section says so
in full, and the tables that follow it are read as the description of the
housekeeping these pages are about, not as a list of files in this checkout.

## Task-board hygiene

| Coverage | Workflow | Cadence | What it does |
|---|---|---|---|
| Orphan issues (not in any project board) | `project-enforce-assignment.yml` | daily 09:23 UTC (digithings-cron) | Comments on unlisted issues so the routing workflow picks them up |
| Stale issues (>90d no activity) | `pipeline-maintenance.yml` — `stale-issues` job | weekly Mon 08:00 UTC | Adds `stale` label + a reminder comment. Not auto-closed. Blocked issues use a 7d threshold |
| Stale PRs (>14d no activity) | `pipeline-maintenance.yml` — `stale-prs` job | weekly Mon 08:00 UTC | Posts an escalation comment on task/cursor/claude/module branches |
| Label coverage drift | `pipeline-maintenance.yml` — `label-coverage` job | weekly Mon 08:00 UTC | One tracker issue listing every open issue missing `priority:*` or `component:*` |
| Project-field coverage | the `coverage` job in `ci-pr-hygiene.yml` | daily 06:00 UTC + on PR (CF clock held off since 2026-10-14, REF-4364) | Runs `scripts/check_project_fields_coverage.py`: every agent-task issue in the TSV with a real phase and a valid model |
| Agent backlog snapshot | `agent-backlog-snapshot.yml` | weekly Mon 06:13 UTC (digithings-cron) | Regenerates `docs/agent-backlog/generated-snapshot.md` |

## Documentation hygiene

| Coverage | Workflow | Cadence | What it does |
|---|---|---|---|
| Broken internal doc links | `pipeline-maintenance.yml` — `doc-links` job | weekly Mon 08:00 UTC | Runs `python3 scripts/check_doc_links.py`, files `[housekeeping] Broken internal doc links — <date>` if any found |
| `agents.yml` ↔ `.claude/` drift | `pipeline-maintenance.yml` — `agents-drift` job | weekly Mon 08:00 UTC | Runs `make agents-init --check`, files an issue if regeneration is needed |
| Per-module `ARCHITECTURE.md` drift | `pipeline-maintenance.yml` — `architecture-drift` job | weekly Mon 08:00 UTC | Runs `scripts/check_architecture_drift.py`: flags modules whose public-interface paths moved ≥3d after their `ARCHITECTURE.md` did (last 30d), one tracker issue for **human** triage. Advisory only — never edits docs |
| ADR numbering | `pipeline-maintenance.yml` — `adr-numbering` job + `ci-docs.yml` | weekly + on PR | Runs `scripts/check_adr_numbering.py`: `docs/adr/NNNN-*.md` must be zero-padded, unique and gap-free; files `[housekeeping] ADR numbering violation — <date>` on breach |
| Doc-link check on every PR | `ci-docs.yml` | on PR | Same check as above, gates PRs with broken links |

## Security

| Coverage | Workflow | Cadence | What it does |
|---|---|---|---|
| Python dependency CVEs | `pipeline-maintenance.yml` — `dependency-audit` job + `security-pip-audit.yml` | weekly + on PR (audit workflow disabled 2026-10-14, REF-4364) | Runs `pip-audit`, files one batched tracker issue (`security:finding`, dispatched at the cursor tier) |
| npm dependency CVEs | `security-npm-audit.yml` (dispatched weekly by the cron Worker) + `ci.yml` — `npm-audit` lane | weekly Mon 06:37 UTC + on PR (audit workflow disabled 2026-10-14, REF-4364) | Runs `npm audit` on the root `apps/*` + `packages/*` workspace closure, blocks HIGH/CRITICAL, surfaces lower severities (accepted advisories in `npm-audit-ignore.txt`) |
| Secret leaks | `security-gitleaks.yml` | on push / PR | Scans for hard-coded secrets, fails CI if any found |
| Protected-path edits | none in this repo | — | `.github/workflows/`, `SECURITY.md`, `docs/scoring/`, `config/litellm.yaml` and `projects/` were guarded by a `scripts/claude-hooks/protected-path-guard.sh` that is not in the tree. Review is the guard; `projects/` is additionally denied by the harness's projects-path guard |
| Live-trading path edits | none in this repo | — | Where the tracked `scripts/hooks/pre-push` is installed (opt-in, `python3 scripts/install_hooks.py install`), it refuses any push that changes a live-trading path without a `Human-Approved-By:` trailer, and the human gate in [quality.md](quality.md#human-gate) still applies |

## Workflow health

This repository runs two workflows, and the rest of this page's cron-dispatched
automation is not here:

| Workflow | Trigger | What it does |
|---|---|---|
| `.github/workflows/public-ci.yml` | `push` to `main`, `pull_request` into `main`, `workflow_dispatch` | The heavy suite: lint, secrets scan (full history on a push, PR range on a pull request), full unit tests, `no-chroma`, TUI and licence checks, and the aggregate `gate` |
| `.forgejo/workflows/public-ci-light.yml` | `pull_request`, `push` to `develop` on the local forge, `workflow_dispatch` | The develop gate: scope, lint, path-mapped `unit-affected` (fail-closed), and the protected `gate` name |

The split and the job-by-job map live in [PUBLIC_CI_SPLIT.md](PUBLIC_CI_SPLIT.md)
and in each workflow's header.

**Not in this repository:** the cron-dispatched housekeeping this section used to
index — `token-canary.yml` (credential expiry), `secret-staleness-check.yml`
(environment gate drift), `pipeline-maintenance.yml` (failure digest, stale
branches) and `pipeline-digiquant-*.yml` (pipeline trackers). Their scripts
(`scripts/check_workflow_tokens.py`, `scripts/secret_staleness_check.py`) and
their inputs (`.github/environments.json`, `docs/ops/SECRETS_INVENTORY.md`) are
absent too, and there is no `make secrets-staleness` target. Two of those checks
read data a public workflow cannot reach at all: the Actions secrets endpoints
need a `repo` token, and an organization's environment rules need `admin:org` —
a workflow's `GITHUB_TOKEN` never carries either.

## Continuous improvement

| Coverage | Workflow | Cadence | What it does |
|---|---|---|---|
| Weekly improvement digest | `pipeline-continuous-improvement.yml` | weekly Sun 22:00 UTC | Collects past-7d PR activity + reviews + scheduled-workflow failures + commit msgs. Feeds to Claude with a pattern-recognition prompt. Files/updates one tracker issue per week with 3-5 prioritized suggestions and effort (S/M/L). Humans review Monday and decide which suggestions become backlog issues via `/spec`. Synthesis is judgment work |

**Why Claude**: pattern recognition across a week of PRs is judgment work, and the cost (1 Claude invocation/week) is trivial. Output is always suggestions for human review — never automated changes.

## Code review

| Coverage | Workflow | Cadence | What it does |
|---|---|---|---|
| Agent PR finalizer | `agent-pr-finalizer.yml` | daily 07:11 UTC (digithings-cron; held off since 2026-10-14, REF-4364) + manual | Backstop for agent PRs; triage, fix dispatch, automerge when eligible |
| PR quality gate | **removed** | — | A `/simplify` + `/review` checkbox gate on `task/*` merges existed as `pr-quality-gate.yml` from #131 (`abc7e541`) until #378 (`5abc4f41`) replaced it with the finish-task skill. Nothing enforces it in CI today. Listed rather than deleted so the gap is visible instead of assumed-covered. |
| PR issue linkage | removed 2026-08 per `docs/adr/0024-drop-pr-linkage-enforcement.md` (was `check-linkage` in `ci-pr-hygiene.yml`) | — | Convention only: `task/<N>-slug` branch or `Fixes #N` in PR body; nothing enforces it |

## Internal board (host-resident clocks)

Everything above runs in GitHub Actions, which cannot see the internal work
board at all: the board is loopback-only and private
(`server.bind: loopback`, 127.0.0.1:<port>), so no off-host clock can read its
routines API. Its automation is a family of launchd jobs on the operator's Mac
(`bin/dt-*` in the operator's internal automation kit, `StartInterval`, logs
under `~/.config/digithings/`). Until recently this index had no row for that board at
all, which is the same class of gap the index exists to make visible.

| Coverage | Clock | Cadence | What it does |
|---|---|---|---|
| Board routines on a `schedule` trigger that never fire | `dt-routine-watch` (script: `bin/dt-routine-watch` in that kit) | launchd, every 300 s | Reads each watched trigger's own `nextRunAt`; once past the boundary plus grace it asks **another system** whether the firing is visible — the routine's run history and the trigger's `lastFiredAt` / `lastResult`. No run and no `lastFiredAt` files an issue. Watches every active, enabled, non-archived schedule trigger (21 of 29 as of 2026-10-06), derived from the board rather than hardcoded, so a routine created tomorrow is watched tomorrow. Also files on its own silence (`self-gap`) and on its own lookup failing (`api-gap`). Runbook: the routine-watch runbook on the internal board |
| Board agent routine runs | **none** | — | A routine that *does* fire writes a run row and creates an execution issue, so its activity is visible on the board; what nothing watched was the firing that never happened. Listed so the remaining half of the gap is visible instead of assumed covered |

Two known limits are accepted on the board (2026-10-06) and documented in the
runbook rather than papered over: pages are unauthenticated and land as
`local-board` (the board mints no durable credential for a daemon; each issue
names the agent that installed it), and a powered-off host cannot report its own
silence — sleep is covered by `self-gap`, power-off is not observable at all.

## Escalation paths

There are no label-based escalation paths any more. Priority and spec quality
are the planning-time levers; merge-time safety is path-based
(`verify_agent_automerge_pr.py` deny-list) plus review coverage
(`ci-review-coverage.yml`). The minimal do-not-merge set (AGENTS.md): digikey
auth/crypto, brokers/live-trading, new external network exposure, PRs into
`main`, release-please PRs.

## Coverage gaps (follow-up)

Tracked as issues (see #3533): none currently open — token validity monitoring
(#3522), npm audit for `apps/` + `packages/` (#3523) and the ADR numbering audit
(#3524) are all implemented.

## Reference

- Tier framework: `docs/agents/EXECUTION_TIERS.md`
- Component routing: `docs/agents/COMPONENT_ROUTING.md`
- Agent workflow: `docs/agents/AGENT_WORKFLOW.md`
- Claude onboarding: `docs/agents/CLAUDE_CODE_ONBOARDING.md`
- Cursor onboarding: `docs/agents/CURSOR_AGENT_ONBOARDING.md`
