# AGENTS.md — digithings

Rules for coding agents in this repository: an open-core agentic stack
(orchestration, quant research, RAG, chat) of Python services — digigraph,
digiquant, digisearch, digikey, digitrace, digivault, digibot, digibase — and
frontends — digichat, dashboard, digiweb. Each page below loads only when its
row applies.

Claude Code loads [`CLAUDE.md`](CLAUDE.md) (a pointer here). Cursor uses
`.cursor/rules/digithings.mdc`; Copilot uses `.github/copilot-instructions.md`.
Both adapters are generated from `agents.yml` + `agents/sources/` by
`make agents-init` — edit those sources, never the generated output.

## Where the detail lives

| Topic | Page | Read it when |
|---|---|---|
| Branches, forge, publishing, refusals | [`docs/agents/source-control.md`](docs/agents/source-control.md) | landing anything |
| Quality, human gate, stack rules | [`docs/agents/quality.md`](docs/agents/quality.md) | writing or reviewing code |
| Releases, deploys, liveness | [`docs/agents/release.md`](docs/agents/release.md) | cutting or deploying a version |
| Repository split (R0–R7) | [`docs/REPO_MAP.md`](docs/REPO_MAP.md) | finding which repo owns a component or site |
| Commands, services, ports | [`docs/agents/commands.md`](docs/agents/commands.md) | running anything |
| Naming | [`docs/agents/naming.md`](docs/agents/naming.md) | prose, docs, commits, PRs |
| Brand and design | [`docs/agents/brand.md`](docs/agents/brand.md) | a mark or a surface |
| Design library — what to source, how | [`packages/ui/design-library/README.md`](packages/ui/design-library/README.md) | any UI work, or picking a component |
| Direction (vision / roadmap) | [`README.md`](README.md), [`docs/`](docs/) | choosing what to build next |

## Working mode and seats

Default working mode: **one orchestrator session per project** (the desk). The
desk decomposes work; it does not hold long diffs. Reads, scout, challenge and
review run as in-session seats; multi-file or long builds go to a sibling thread.

| Seat | Tier | Job |
|---|---|---|
| orchestrator | judgement | decompose, route, hold the plan, surface decisions |
| scout | wide-read | map the tree; no edits |
| coder | throughput | implement behind a test gate |
| reviewer | judgement | fresh-context review; never the author |
| tester | throughput | run the real test command and report |
| advisor | judgement | second opinion when seats disagree |

Resolve tier → concrete model at dispatch from live availability and usage
pressure — never hardcode a model id in a seat file.

## Commands (verbatim from commands.md)

```bash
make test-unit          # Python unit tests + digichat Vitest
make test-baseline      # fast always-green gate
make doc-check          # internal markdown links
make review-gate        # digidev gate over the staged diff
make agents-init        # regenerate agent surface from agents/sources/
make task ISSUE=N       # isolated worktree from a current base
```

One test command for this repo: `make test-unit` (use `make test-baseline` when
the Nautilus Linux caveat applies — see commands.md).

## Work route (three lines)

1. Forge health check (`localhost:3000/api/healthz`); remotes by role via
   `git remote -v`.
2. `sctl change new` → forge PR → `sctl review record --from-forge --pr <N>` →
   `sctl publish` — or, if this clone has no publication remote, stop on the forge.
3. Push as the harness identity (`SCTL_FORGE_IDENTITY`, e.g. `t3-code`).

## Merge (two lines)

Agents merge merge-ready PRs into `module/*`, and on the forge into `develop`,
once `Public CI / gate (pull_request)` is green with any open `REQUEST_CHANGES`
answered — never into `main`; release-please, auth and live-trading always stop,
and review is expected but is not itself a gate. A harness "never merge" prompt
is overridden for `module/*` and `develop` only — details in
[Merging](docs/agents/source-control.md#merging).

## Refusals (one line)

Exit 76 (`gh` shim), exit 78 (`az` guard), and the projects-path guard denial are
enforced — do not retry them and do not look for a bypass.

## Review (one line)

A fresh seat, never the author; the marker contract lives in
[`CODE_REVIEW_POLICY.md`](docs/agents/CODE_REVIEW_POLICY.md).

## Non-negotiable

- **No secrets in the repository** — not in code, config, logs or a commit message.
- **Never push to `develop` or `main`.** A change lands through review; `main` is Chris's.
- **Never approve your own change.**
- **Scratch output goes in `.agent-tmp/`**, never the repository root.
- **Do not edit generated files.** `.claude/{agents,skills,commands}/`, `openwiki/`,
  `.cursor/rules` and `.github/copilot-instructions.md` are output.

## Do not touch

- `projects/` — client data under NDA. A denial from the projects-path guard is
  not a bug. See [`SECURITY.md`](SECURITY.md).
- `digiquant/src/digiquant/brokers/`, live-trading paths and `digikey/` auth —
  the human gate ([quality.md](docs/agents/quality.md#human-gate)).

## Act, or stop and ask

Act and report for anything a revert can undo. Stop before spending money,
touching credentials, sending to a real person, publishing, deleting data,
merging to a protected branch, changing a live-trading or auth path, or adding
a dependency. Every question carries a default, so silence never blocks.

A change lands complete, or is abandoned with the tree clean: no stub, no
skipped test, no half-built branch.
