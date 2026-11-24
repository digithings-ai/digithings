# Repository map

digithings is **eight repositories, not one**. Each repository owns itself: its
own CI, its own review, its own release, its own deploy. No repository is a
subdirectory of another, and none is a checkout of another.

The eight are about **ownership**, not about directory shape. This repository —
R0 — is itself a workspace: the public services and libraries are packages in
one tree, under one lockfile and one gate, which is a monorepo in the ordinary
sense. What left the tree is the private components and the platform CI; what
stayed is the public core, deliberately in one checkout so a contributor needs
one clone to build and test it.

This page is orientation only. A repository's own `README.md` is the source of
truth for what it builds and how it ships; this map does not restate those
details and does not grant access to any of the private repositories.

## The eight

| Id | Repository | Visibility | What it owns |
| --- | --- | --- | --- |
| **R0** | [`digithings`](https://github.com/digithings-ai/digithings) — *this repository* | public | The open-source core: the Python services (`digigraph`, `digiquant`, `digisearch`, `digikey`, `digitrace`, `digivault`, and the `digibase` / `digillm` / `digifetch` / `digiskills` / `digibot` / `digidev` / `digivoice` libraries), the digichat app and the digiweb design reference, the shared frontend packages under `packages/`, and the self-host stack. |
| **R1** | `digiquant-strategies` | private | Proprietary trading strategies and signals for the public `digiquant` engine. |
| **R2** | `digiquant-stack` | private | Proprietary digiquant backend: research pipeline, execution routing, data and broker adapters, desk API and database schema. |
| **R3** | `digiquant-web` | private | The digiquant.io site and the digiquant desk served under `/app`, as static exports. |
| **R4** | `digithings-web` | private | The digithings.ai site, the book and docs surfaces, and the brand kit. |
| **R5** | `digithings-stack` | private | The shared production platform: the Cloudflare Workers and the platform CI that a deploy runs through. |
| **R6** | `digichat-tenants` | private | Tenant content, seeds and config for hosted digichat deployments. |
| **R7** | *name withheld* | private | Confidential research automation. The name is withheld from the public tree — R0's private-terms guard rejects it — and the repository is not described further here. |

Only R0 is public. R1–R7 are named so that a reader of the public tree knows
where a component lives, not because they are installable or browsable from
here.

## How the public core and the private components meet

The private repositories depend on R0 through published artifacts, not through a
shared checkout:

- **Python** — R1 and R2 install a pinned, signed tag of their own distribution
  and import the public engine from the published `digi*` packages.
- **TypeScript** — the private frontends (R3, R4) render the shared
  `@digithings-ai/*` packages published on the public npm registry at exact
  versions.

That direction is deliberate: R0 publishes first, and a private repository pins
what it consumes. A change to R0 does not reach R1–R7 until they bump their pin.

## Why the private components are not in this tree

The layout used to be a single monorepo: every service, every frontend, every
private component and every deployable workflow in one tree. The private
components and the platform left it. R0 keeps the public modules together on
purpose — one clone, one lockfile, one gate for everything a contributor builds
and tests — while the split gives each of the other seven one owner, one gate
and one release cadence, and keeps proprietary code and platform CI out of the
public tree.

Consequences worth knowing:

- **A path that starts with another component's name is not a path in this
  repository.** `apps/digiquant-web/`, `cloudflare/*`, `scripts/local-ci/` and
  the platform workflows are R3/R4/R5 material.
- **This repository's CI is two workflows.** The light Forgejo job
  (`.forgejo/workflows/public-ci-light.yml`) runs on every pull request and the
  full GitHub suite (`.github/workflows/public-ci.yml`) runs on promotion;
  [`agents/PUBLIC_CI_SPLIT.md`](agents/PUBLIC_CI_SPLIT.md) says which job runs
  what. Platform lanes, the merge queue and the local-ci gate live in R5.
- **Both static sites are built elsewhere.** digithings.ai comes from R4 and
  digiquant.io from R3; neither is built or deployed from this tree, and if you
  cannot find a build script here that is why.
- **Architecture decision records are historical.** ADRs under
  [`docs/adr/`](adr/) and older entries in [`docs/VISION.md`](VISION.md) that
  say "monorepo" are recording the world as it was when they were written. They
  are not updated to match the split; read them as dated records.

## Where to go next

| Question | Read |
| --- | --- |
| How do I work in this repository? | [`AGENTS.md`](../AGENTS.md), [`ONBOARDING.md`](../ONBOARDING.md) |
| What is in the R0 tree? | [`ARCHITECTURE.md`](../ARCHITECTURE.md) |
| How do I self-host it? | [`docs/SELF_HOST.md`](SELF_HOST.md) |
| What deploys where? | [`docs/DEPLOYMENT.md`](DEPLOYMENT.md) (R0-side view) |
| What did the split change? | [`docs/adr/`](adr/) |
