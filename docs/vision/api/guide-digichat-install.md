---
title: "digichat install — guide"
type: reference
status: generated
created: 2026-10-02
tags:
  - api
  - guide
---
# digichat install

> Install digichat from a pinned GHCR release — Profile A (digigraph) vs Profile B (Foundry).

digithings ships **self-hosted** AI infra. Clients install digichat **releases from GitHub** and run them in their cloud or on-prem. There is no live shared digichat SaaS for clients. `digithings.ai/chat` is digithings' own install of the same product.

### Install unit

```bash
docker build -f apps/digichat/Dockerfile \
  --build-arg DIGICHAT_VERSION=0.1.0 \
  --build-arg DIGICHAT_REVISION="$(git rev-parse HEAD)" \
  -t digichat:0.1.0 .
```

- Git tag: `digichat-v0.1.0` (moving until the public release; no numbered `digichat-v2.x` tag is cut)
- Published image: `ghcr.io/digithings-ai/digichat:v0.1.0-<short sha>` (immutable, one per cut — pin this or the digest recorded in the cut's release doc, `docs/release/v0.1.0.md`) and `ghcr.io/digithings-ai/digichat:v0.1.0` (moving pointer; the next cut replaces it). `v0.1.0` is the canonical digichat spelling; the bare `:0.1.0` that the GHCR module publish pushes on `main` is legacy for digichat (first published 2026-10-21; private, pull with a `ghcr.io` credential). The earlier `v2.x` images stay in GHCR; the `v2.4.x`–`v2.6.3` tags have no image. Without registry access, build from source.
- Changelog: `apps/digichat/CHANGELOG.md`
- Pin by digest once you publish the image yourself — do not rely on `:latest`.

### Profiles

- **A — digigraph stack** — digichat + db + digikey + digigraph + LiteLLM + digivault. Adapters: digigraph owns digillm→LiteLLM and digivault.
- **B — Azure AI Foundry** — digichat + db only (`DefaultAzureCredential`). For client Azure environments; digithings has no Azure.

### Profile A (digigraph)

```bash
cp infra/digichat-release/.env.profile-a.example \
   infra/digichat-release/.env.profile-a
# edit AUTH_SECRET, DIGIKEY_BFF_TOKEN, DIGICHAT_EMBED_TENANTS, DIGI_IMAGE_TAG, provider keys

make digichat-profile-a-up
```

Does not start digiquant / digisearch / digitrace / heartbeat. Full operator guide: `docs/digichat/INSTALL.md`. Minimal compose overlays live under `infra/digichat-release/`.

See also [[digichat]].
