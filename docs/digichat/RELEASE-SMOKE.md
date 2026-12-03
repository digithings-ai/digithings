# digichat release smoke checklist

> **Correction (2026-12-02): the version and the tag are moving.** DigiChat is on
> the moving `0.1.0` release line (Chris, 2 Dec 2026): the branch is
> `release/v0.1.0`, the tag is `digichat-v0.1.0`, and no new `digichat-v2.x` tag is
> cut. Two caveats. The tag is **not signed yet**: the release signer
> (`scripts/release/sign_tag.py` in digithings-stack) admits the `digichat`
> prefix for this repo, but signing needs a session that holds the release
> identity, so this cut ships marked **needs signing**. And a moving image tag is
> overwritten by the next cut, so pin a
> **digest**, not `v0.1.0`, if you need to stay on one build. The checklist below
> is unchanged.

> **History (2026-10-21).** `publish-digichat-image.yml` (REF-1294) published on a
> `digichat-vX.Y.Z` tag, and `v2.6.4` and `:latest`
> were pushed to `ghcr.io/digithings-ai/digichat` on 2026-10-21 (run 94; private
> package, pull with a `ghcr.io` credential). The `v2.4.x`–`v2.6.3` tags still
> have no image behind them; for those, or without registry access, substitute a
> local build. The steps themselves — probe, health, embed, Foundry — remain
> correct for whatever image you run.

## Identity

| Artifact | Value |
|---|---|
| Git tag | `digichat-v0.1.0` (moving; re-cut at every release; needs signing) |
| Published image | `ghcr.io/digithings-ai/digichat:v0.1.0-<short sha>` (immutable, published once — the deploy pin) and `ghcr.io/digithings-ai/digichat:v0.1.0` (moving pointer, replaced by the next cut). `v0.1.0` is the one canonical digichat spelling; the bare `ghcr.io/digithings-ai/digichat:0.1.0` — the raw tag `.github/workflows/publish-ghcr-images.yml` pushes for every module on `main` — is **legacy** for digichat, but it is still what the self-host compose pulls (`infra/self-host/compose.ghcr.yml`, `pull_policy: always`, pinned to `:0.1.0` by `tests/config/test_compose_ghcr_publish.py`); moving that file onto the suffixed name is a separate change. Deploy the suffixed name or the digest recorded in `docs/release/v0.1.0.md`, never the moving pointer; the earlier `v2.x` images stay in GHCR for clients already pinned to them — or build locally, or import to your own registry |
| Changelog | `apps/digichat/CHANGELOG.md` |
| Install unit | **a built image** — not npm (`private: true`) |
| Current app version | `0.1.0` (`apps/digichat/package.json` on `develop`) |

The release operator records each cut's immutable name and digest in its release
doc, `docs/release/v0.1.0.md` (created on `release/v0.1.0` at the cut), by hand:
no tool writes that file. That record is also where the rollback target is
written down — the previous cut's digest and suffixed name, because a "previous
moving tag" no longer exists once the tag is replaced, while its immutable name
stays in the registry.

Existing clients run digichat images already imported into their own Azure
registry. Those copies are unaffected by anything here.

Prefer a digest pin. Do not use `:latest` in production.

## Checklist

1. [ ] Build or import the image, and record its digest:
       `docker inspect --format '{{ index .RepoDigests 0 }}' <image>`
2. [ ] Confirm the image carries its source revision, then probe it:
       `docker inspect --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}' <image>`
       `docker run --rm --entrypoint curl <image> -sf http://127.0.0.1:3000/api/health`  
   (or start with required Auth env + db and `curl` host-mapped `/api/health`)
2b. [ ] Bind the image to the tag, per
       `docs/ops/digichat-tenanta-aca.md` §2.
3. [ ] Embed smoke: Profile A tenant fixture (`backend.type: digigraph`) — tool rows + answer via digigraph (not direct OpenRouter from digichat)
4. [ ] Optional: Foundry smoke only when Azure credentials are available (CI secrets or local MI) — skip if unavailable

## Profile A stack pull (Pick 2)

Requires stack images on GHCR (`DIGI_IMAGE_TAG` after `publish-service-images.yml` on `main`).

1. [ ] `docker pull ghcr.io/digithings-ai/digikey:${DIGI_IMAGE_TAG}`
2. [ ] `docker pull ghcr.io/digithings-ai/digigraph:${DIGI_IMAGE_TAG}`
3. [ ] `docker pull ghcr.io/digithings-ai/digivault:${DIGI_IMAGE_TAG}`
4. [ ] `docker pull ghcr.io/digithings-ai/digichat:v${DIGICHAT_VERSION}`
5. [ ] `make digichat-profile-a-up` (no `--build`)
6. [ ] `curl -sf http://127.0.0.1:8005/healthz` (digikey)
7. [ ] `curl -sf http://127.0.0.1:8000/healthz` (digigraph)
8. [ ] `curl -sf http://127.0.0.1:8004/healthz` (digivault)
9. [ ] `curl -sf http://127.0.0.1:3005/api/health` (digichat)
10. [ ] Embed smoke: digigraph tool row (not direct OpenRouter from digichat)

## Related

- Client install: INSTALL.md
- Product model: digichat-self-hosted-release.md

Release candidate reviewed by the owner for the 0.1.0 cut.
