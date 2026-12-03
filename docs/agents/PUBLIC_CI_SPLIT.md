# Public CI split — light Forgejo / full GitHub

Approved 2026-11-21. The plan behind it is held outside this repository; this page is its public summary.

## Workflows

| File | Host | When | Required check |
|---|---|---|---|
| [`.forgejo/workflows/public-ci-light.yml`](../../.forgejo/workflows/public-ci-light.yml) | Forgejo | every PR / push to `develop` | `Public CI / gate` (light aggregate) |
| [`.forgejo/workflows/image-build-check.yml`](../../.forgejo/workflows/image-build-check.yml) | Forgejo | every PR (unfiltered; `affected` decides), push to `develop` touching an image or its build inputs | **required on develop**: `Image build check / dockerfile-static (pull_request)`, `Image build check / affected (pull_request)` |
| [`.github/workflows/public-ci.yml`](../../.github/workflows/public-ci.yml) | GitHub | PRs into `main` (sync/promotion), push to `main` | `Public CI / gate` (full) |

Forgejo reads only `.forgejo/workflows/` when that directory exists and hides `.github/workflows/` entirely, so the light workflow is the only producer of `Public CI / gate` on develop; the two required image-build contexts come from the second Forgejo workflow ([Forgejo docs](https://forgejo.org/docs/latest/user/actions/overview/), Codeberg forgejo#14244).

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

## Image build check

`.forgejo/workflows/image-build-check.yml` is a third workflow, separate from both suites
above. It builds the images a change touches, and it never pushes, logs in, or reads a secret
(`--no-push`, an empty docker config). It is **not** part of the protected `Public CI / gate`
aggregate, which it does not touch: it reports its own check contexts
(`Image build check / dockerfile-static`, `Image build check / affected`, `/ build <image>`).

**Two of those contexts are required on develop** (applied 2026-12-03):
`Image build check / dockerfile-static (pull_request)` and
`Image build check / affected (pull_request)`. The nine `build <image>` legs stay unrequired —
they are `skipped` when nothing is affected, and requiring a check that reports `skipped` is a
question this repository has not settled. The required pair is why the `pull_request` trigger
carries no `paths:` filter: a required context has to exist on every head, and a filtered
workflow produces it only where the diff matches. A PR opened before the check became required
therefore cannot merge until its head is refreshed.

Two jobs do the work, and `affected` decides which legs of the build matrix run:

| Job | What it proves | Cost |
|---|---|---|
| `dockerfile-static` | every contract Dockerfile parses, every `COPY`/`ADD` source exists in the build context, no `:latest` or untagged `FROM` | seconds, no network |
| `build <image>` | the affected images actually assemble | ~20 s (digikey) to ~30 s (digivault-mcp) measured |

`scripts/ci/image_build_check.py` owns the contract (which Dockerfiles are built, which are
excluded and why) and the path filtering; `tests/config/test_image_build_check.py` fails if the
workflow matrix and the script drift, if a Dockerfile in `ci/licence-gate/images.json` is neither
built nor excluded with a reason, or if the workflow ever gains a push or a secret.

### Why kaniko, and why arm64 only

The runner cannot run `docker build`. Measured 2026-12-02 against the Lima VM `ci-runner`
(`aarch64`, Docker 29.1.3, `/etc/forgejo-runner/config.yaml`: label
`ubuntu-latest:docker://node:22-bookworm`, `container.privileged=false`, `docker_host: "-"`),
reproducing a job container with `docker run --cpus=2 --memory=6g node:22-bookworm`:

| Attempt | Result |
|---|---|
| `docker` / `buildx` | absent in the job container; no daemon socket, and the host has no buildx plugin |
| `buildah bud --isolation=chroot --storage-driver=vfs` | `Error during unshare(CLONE_NEWUSER): Operation not permitted` |
| `podman build --isolation=chroot --storage-driver=vfs` | `cannot clone: Operation not permitted` / `cannot re-exec process` |
| `mount -t tmpfs`, `unshare --user` | `permission denied` / `Operation not permitted` (default caps `a80425fb`, no `CAP_SYS_ADMIN`) |
| `chroot / /bin/true` | works (`CAP_SYS_CHROOT` is in the default set) |
| kaniko executor (fetched with `skopeo`, run directly) | builds; `digikey` 21 s, `digivault-mcp` 30 s, `--no-push` honored |

So the build legs fetch the executor straight out of its image with `skopeo` (pure userspace, no
`unshare`) and run it in-jobby. Nothing about the runner needed to change. This is why the
workflow pins the executor by manifest-list digest: it is a downloaded binary running against
pull-request code.

The runner has no `qemu` binfmt (only `python3.12` is registered) and no buildx, so a
`linux/amd64` build cannot run there at all. **amd64 is covered by the GHCR publish workflow**
([`.github/workflows/publish-ghcr-images.yml`](../../.github/workflows/publish-ghcr-images.yml)),
which builds and pushes multi-arch on GitHub with buildx + QEMU — but only from `main`, so
amd64 breakage is caught at promotion, not on the PR. The images this check builds are therefore
arm64-native only: a green build here says the Dockerfile and its context still assemble, not
that both architectures do.

Two images are in the contract but **opt-in** (`workflow_dispatch` with `include_heavy`), because
their dependency closure does not fit the light runner's job clock and would hold one of its two
slots: `digisearch` (chromadb + onnxruntime + the minilm extras) and `digiquant` (nautilus-trader).

On a **pull request** the workflow is deliberately unfiltered: `dockerfile-static` and `affected`
(~3 s each) run on every head so the two contexts always exist, and `affected` then decides which
legs build — count 0 skips the build job entirely. A **develop push** stays path-filtered to the
Dockerfiles, `pyproject.toml`/`uv.lock` (the shared workspace inputs every service image installs
from), and this workflow and its script. A change confined to
a package's `src/**` does **not** trigger a rebuild: with two runner slots, seven image builds per
PR would queue the light gate out. That gap is deliberate, and it is why `dockerfile-static` runs
first — the failure it catches (a `COPY` source that no longer exists) is the one a package
rename actually produces.

### Admin option: a docker-capable label

If Admin ever wants amd64 builds on the forge, the shape is a second runner label in host mode
(`docker_host` unset, so jobs reach the VM's daemon) plus buildx and `qemu` binfmt on the VM.
That is **root-equivalent on the VM**: a job with the daemon socket can start a privileged
container and edit the runner's own config, so such a label must be restricted to `develop`
pushes and never offered to pull-request code from a fork. It is not shipped here — nothing in
this change needs it, and the arm64 check above works with the runner as it is.

## Admin / DigiDev (out of this PR)

- Admin: **(2026-11-21, superseded 2026-12-03)** no protection change at the time — Forgejo `develop` kept requiring `Public CI / gate`, which the light workflow now reports. `develop` now also requires the two image-build contexts (see the table above); runner capacity 2 + cgroups still pending.
- DigiDev: preflight keeps waiting on `Public CI / gate` (context matching ignores the `(event)` suffix); there is no `gate-light` context to read.
