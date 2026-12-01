# Public CI split — light Forgejo / full GitHub

Approved 2026-11-21. The plan behind it is held outside this repository; this page is its public summary.

## Workflows

| File | Host | When | Required check |
|---|---|---|---|
| [`.forgejo/workflows/public-ci-light.yml`](../../.forgejo/workflows/public-ci-light.yml) | Forgejo | every PR / push to `develop` | `Public CI / gate` (light aggregate) |
| [`.github/workflows/public-ci.yml`](../../.github/workflows/public-ci.yml) | GitHub | PRs into `main` (sync/promotion), push to `main` | `Public CI / gate` (full) |

Forgejo reads only `.forgejo/workflows/` when that directory exists and hides `.github/workflows/` entirely, so the light workflow is the only producer of the protected check on develop ([Forgejo docs](https://forgejo.org/docs/latest/user/actions/overview/), Codeberg forgejo#14244).

## Old job → new location

| Old (pre-split Public CI job) | Forgejo light | GitHub full |
|---|---|---|
| `scope` | `scope` | `scope` |
| `lint` | `lint` (+ cheap `check_example_credentials.py`, `check_doc_links.py`) | `lint` (+ `check_doc_links.py`) |
| `secrets` (gitleaks + PII + example-credential) | — (example-credential only, in lint) | `secrets` |
| `unit` (full) | — | `unit` |
| _(new)_ `unit-affected` | `unit-affected` via `scripts/ci/unit_affected.py` (fail-closed map) | — |
| `no-chroma` | — | `no-chroma` |
| `tui` | — | `tui` |
| `licence` | — | `licence` |
| _(new)_ `licence-contract` (import-linter MIT→commercial contract, L1 of the licence SPLIT PLAN) | — | `licence-contract` |
| `gate` | `gate` (light aggregate) | `gate` (full) |

Nothing was deleted: every pre-split check still runs on the GitHub full suite (or, for
example-credential, only on light lint). The doc-link check was the exception — the pre-split
`docs.yml` was deleted and nothing replaced it, so it ran nowhere until #402 gave it a step in
both lint jobs.

## unit-affected

`scripts/ci/unit_affected.py` diffs merge-base…HEAD, maps path prefixes to pytest roots (see `PREFIX_MAP` in the script; aligned with [CI_CONVENTIONS.md](CI_CONVENTIONS.md) component → `tests/{db,dc,…}`).

- Docs / workflow-only → skip `unit-affected` (`docs_only`).
- Mapped code → run those pytest paths with `-m unit`.
- Unmapped code path → **exit 2** (fail-closed); extend `PREFIX_MAP`.

## Merge pushes skip `lint`

A push to `develop` that is a **merge commit** skips `lint`. A merge adds no file content its
parents did not already carry, and every check in that job is per-file, so the merge has already
been linted — on the `develop` tip or on the pull request branch. What it costs is one of the
runner's two job slots, and with two slots a held slot is another run's job waiting: measured
2026-11-24, `lint` was 89 of the 725 slot-seconds that six consecutive runs used, all of it on
merge pushes.

The rule reads the commit's parent count (two parents = merge), not the message, so a rebase or
squash merge — a single-parent commit — still lints, and so does an ordinary direct push. `gate`
counts `skipped` as success, so the protected `Public CI / gate` context is unchanged.

## `lint` does not sync the workspace

`lint` used to run `uv sync --frozen --all-packages` — 113 packages, ~9 s of a 24–37 s job —
for one reason: to put `ruff` on PATH, so the next step could run `uv run --no-sync ruff` on the
binary it had just installed. Ruff is a standalone wheel that reads its configuration from the
tree, so the step is gone. `uv tool run "ruff==<pin>"` runs the same binary in its own venv, with
the pin read from `uv.lock`, so the light gate and a developer's own `ruff` cannot drift
and a lockfile bump needs no second edit. Measured 2026-11-24.

`.github/workflows/public-ci.yml` still syncs for its own `lint`; the same cut applies there and
is deferred while GitHub Actions minutes are unavailable (AGENTS.md, until 2026-11-30).

## Admin / DigiDev (out of this PR)

- Admin: **no protection change** — Forgejo `develop` keeps requiring `Public CI / gate`, which the light workflow now reports. Runner capacity 2 + cgroups still pending.
- DigiDev: preflight keeps waiting on `Public CI / gate` (context matching ignores the `(event)` suffix); there is no `gate-light` context to read.
