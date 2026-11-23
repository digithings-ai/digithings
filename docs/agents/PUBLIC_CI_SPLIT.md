# Public CI split — light Forgejo / full GitHub

Approved Chris 2026-11-21 (card 03:35). Plan: digidev-workspace `private/lanes/digithings/ci-split-plan.md`.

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
| `lint` | `lint` (+ cheap `check_example_credentials.py`) | `lint` |
| `secrets` (gitleaks + PII + example-credential) | — (example-credential only, in lint) | `secrets` |
| `unit` (full) | — | `unit` |
| _(new)_ `unit-affected` | `unit-affected` via `scripts/ci/unit_affected.py` (fail-closed map) | — |
| `no-chroma` | — | `no-chroma` |
| `tui` | — | `tui` |
| `licence` | — | `licence` |
| `gate` | `gate` (light aggregate) | `gate` (full) |

Nothing was deleted: every pre-split check still runs on the GitHub full suite (or, for example-credential, also on light lint).

## unit-affected

`scripts/ci/unit_affected.py` diffs merge-base…HEAD, maps path prefixes to pytest roots (see `PREFIX_MAP` in the script; aligned with [CI_CONVENTIONS.md](CI_CONVENTIONS.md) component → `tests/{db,dc,…}`).

- Docs / workflow-only → skip `unit-affected` (`docs_only`).
- Mapped code → run those pytest paths with `-m unit`.
- Unmapped code path → **exit 2** (fail-closed); extend `PREFIX_MAP`.

## Admin / DigiDev (out of this PR)

- Admin: **no protection change** — Forgejo `develop` keeps requiring `Public CI / gate`, which the light workflow now reports. Runner capacity 2 + cgroups still pending.
- DigiDev: preflight keeps waiting on `Public CI / gate` (context matching ignores the `(event)` suffix); there is no `gate-light` context to read.
