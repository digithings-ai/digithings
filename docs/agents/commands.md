# Commands

What to run, and the two traps that have cost real PRs.

```bash
make test-unit          # Python unit tests + digichat Vitest (no stack running)
make test-baseline      # fast always-green gate: imports, schemas, CLI
make readiness          # repo-health panel for housekeeping shifts (advisory, never a gate)
make task ISSUE=N       # isolated worktree for a backlog task, cut from a current base
make doc-check          # internal markdown links
make review-gate        # digidev gate over the staged diff (.digidev/gate.py)
ruff check .            # lint standard; green at develop
ruff format <paths>     # format only what you changed — `ruff format .` rewrites ~204 untouched files (#408)
make stack-local        # the backend, host-native, no Docker
make agents-init        # regenerate the agent surface from agents/sources/
make hooks-install      # install the pre-push branch-name hook
```

## Services and ports

`make stack-local` starts digigraph `:8000` (LangGraph orchestration), digiquant `:8001`
(NautilusTrader; research and portfolio sub-graphs under `digiquant/src/digiquant/`), digisearch
`:8002` (RAG), digitrace `:8003`, digivault `:8004` (markdown vault, profile `digivault`), digikey
`:8005` (JWT and API keys) and LiteLLM `:4000`; digibot handles heartbeat and audit, digibase is the
shared library. Stop it with `./scripts/stop_stack_local.sh`. Frontends: digichat `:3005` in the stack
(`make digichat-dev` serves `:3000`), the dashboard in `apps/dashboard` (the digiquant operator surface
at `/dashboard/`), digiweb in `apps/digiweb` (design reference and brand studio).

```bash
# a dev key for the local stack
export DIGIKEY_DATABASE_URL="sqlite:////workspace/.local_digikey.sqlite" DIGIKEY_ALLOW_DEV_GLOBAL=1
python -m digikey.cli issue-key --tenant default --label dev --scopes '*' --kind dev_global
```

## The `npm ci` lockfile trap

`npm ci` on macOS rewrites `package-lock.json` and drops the `libc` field from the four Linux x64
native bindings (`@tailwindcss/oxide-linux-x64-*`, `@unrs/resolver-binding-linux-x64-*`), which fails
CI's `test_package_lock_platform_coverage.py` with `should declare libc [glibc], got None`. Before
committing a lockfile change, check the diff shows only your intended edit; if the `libc` rows are gone,
restore from the base branch and re-apply — a local-tooling artifact, not a dependency change.

## Agent surface

`.claude/{agents,skills,commands}/`, `.cursor/rules` and `.github/copilot-instructions.md` are all
generated from `agents/sources/` by `make agents-init`, and CI enforces idempotence — edit the source,
never the output. Active slash commands: `/triage <pr>`, `/spec`, `/task <issue>`, `/normalize`,
`/review <pr>`, and the OpenSpec trio `/opsx-propose`, `/opsx-apply`, `/opsx-archive`.

**Linux caveat.** NautilusTrader can `SIGABRT` when backtest-engine tests run under pytest on Linux
(#42), aborting `make test-unit` mid-run; use `make test-baseline` plus a targeted `pytest -m unit`.
