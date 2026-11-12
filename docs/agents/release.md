# Release

How a version is cut, where it is deployed, and which endpoint a probe should read.

## Release cadence (release-please)

The `release-please-*.yml` workflows (digichat, digiskills, …) propose a release PR on every
qualifying push to `develop` and keep updating that **same** PR as more commits land — that
accumulation is the design. The version maths (feat → minor, fix → patch, `BREAKING CHANGE` → major) is
Conventional Commits doing its job.

**Merging that PR is a separate, deliberate decision, not routine PR hygiene.** A green, mergeable
release PR is an unmerged proposal: leave it open until a release is actually intended, for example
paired with a real deploy. Merging because CI passed forecloses the accumulation and forces the next
commit into a brand-new release — three digichat releases (1.1.0, 1.2.0 and a same-day 1.2.1
proposal) landed within about 48 hours that way in 2026-08, none tied to a release decision.

`release-please-digichat` keeps targeting `develop`, so the bump and the `digichat-vX.Y.Z` tag stay on
`develop`. Do not re-target it at `main`: the squashed promotion commit then reads as a no-op and the
changelog empties out.

**Every release also gets its own branch, cut from `main`** once the promotion lands — one branch per
released version, at the promotion commit. It is that version's maintenance line, not a staging gate:
features accumulate on `develop`, and by the time the branch exists the version is already deployed.
A patch continues the chain (`release/vX.Y.(Z+1)` from `release/vX.Y.Z`), the fix is cherry-picked
onto `develop` so the next promotion carries it, and a release branch is never merged into `main`.
Recipes: [`BRANCHING.md`](../../BRANCHING.md#cutting-a-release).

## Deployments

- **digithings.ai** — Cloudflare Pages via `scripts/build-digithings.sh`. The legacy `static.yml`
  GitHub Pages workflow was removed in the 2026-06 cleanup; do not use GitHub Pages for this domain.
- **digiquant.io** — Cloudflare Pages git-integration on this monorepo, building `dist/` with
  `scripts/build-digiquant.sh` from `main`. That is the sole delivery path: the split publish repo in
  [ADR 0012](../adr/0012-digiquant-io-split-repo.md) was never created, and
  `.github/workflows/deploy-digiquant-cloudflare.yml` is a PR build check, not the deploy.

## Liveness vs status

- `GET /healthz` — liveness probe. Auth-exempt, always `{"ok": true}`, no downstream checks.
- `GET /v1/status` (digitrace) — operator diagnostic, not for load balancers.

## OpenWiki

The generated `openwiki/` tree is a just-in-time evidence index, not startup reading. Source code and
tests are authoritative; a brief's unknowns are verification gaps, not requirements. Prefer the
narrowest quiet validation that proves the changed behaviour, and preserve complete failure output. A
scheduled workflow refreshes it — do not hand-edit generated pages; change the source, not the output.
