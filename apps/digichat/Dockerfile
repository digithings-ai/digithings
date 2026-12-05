# digichat — Next.js standalone.
# Build from the REPO ROOT (compose: context '.', dockerfile apps/digichat/Dockerfile):
# the root lockfile pins the install. @digithings-ai/ui (design tokens included)
# comes from tarballs (digichat-ui and hero-banner live under ui)
# (scripts/package_r5_image_inputs.py), not from a sibling-tree COPY. The only
# app tree copied is apps/digichat.
FROM node:22-alpine@sha256:1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a AS deps
WORKDIR /app
RUN apk add --no-cache libc6-compat
COPY package.json package-lock.json ./
COPY apps/digichat/package.json apps/digichat/
COPY image-packages/digichat/manifests/ui/package.json packages/ui/package.json
COPY image-packages/digichat/manifests/catalog/package.json packages/catalog/package.json
COPY image-packages/digichat/manifests/perf-math/package.json packages/perf-math/package.json
COPY image-packages/digichat/manifests/digifonts/package.json packages/digifonts/package.json
COPY image-packages/digichat/manifests/dashboard/package.json /tmp/dashboard-package.json
# R0's lockfile has no dashboard workspace, so installing the copied manifest
# there would make npm ci refuse an out-of-sync tree. Keep it for the monorepo
# build, where the lockfile does name the workspace.
RUN if grep -q '"apps/dashboard"' package-lock.json; then \
      mkdir -p apps/dashboard && cp /tmp/dashboard-package.json apps/dashboard/package.json; \
    fi \
 && npm ci --workspace apps/digichat --include-workspace-root

FROM node:22-alpine@sha256:1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a AS builder
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
# /embed frame-ancestors are set at request time by src/proxy.ts from runtime
# DIGICHAT_EMBED_HOSTS and/or DIGICHAT_EMBED_TENANTS host keys.
# Do NOT pass DIGICHAT_EMBED_TENANTS as a build-arg (tokens in layer history).
# DIGICHAT_EMBED_HOSTS build-arg is unused for CSP after runtime proxy; omit it.
COPY --from=deps /app ./
COPY image-packages/digichat/npm/ /tmp/digi-npm/
# Unpack the published package trees over the manifests npm ci linked.
# Grammar moved into the package (WS1): chat-digichat.css ships with
# packages/ui, so no gallery COPY is needed anymore (#3717 closed).
RUN tar -xzf /tmp/digi-npm/digithings-ai-ui-*.tgz -C packages/ui --strip-components=1 \
 && tar -xzf /tmp/digi-npm/digithings-ai-catalog-*.tgz -C packages/catalog --strip-components=1 \
 && tar -xzf /tmp/digi-npm/digithings-ai-perf-math-*.tgz -C packages/perf-math --strip-components=1 \
 && tar -xzf /tmp/digi-npm/digithings-ai-digifonts-*.tgz -C packages/digifonts --strip-components=1
COPY apps/digichat ./apps/digichat
COPY tsconfig.base.json ./tsconfig.base.json
# BYOK provider pins are imported from the repo-root config (#5020).
COPY config/byok-providers.json ./config/byok-providers.json
# No edition at build time: branding (the "powered by digichat" credit) is a
# config.yaml setting, on unless the deploy sets `chrome.attribution: false`,
# so one image serves the public and OEM deployments.
# Same bake as infra/docker/Dockerfile.digichat-cloudflare: health version matches package.json.
# sharp is an optionalDependency of next, not a dependency of this app, so the
# standalone trace carries it whatever apps/digichat/package.json says. Nothing
# here loads the image optimiser (next.config.ts sets images.unoptimized and
# tests/scripts/test_no_next_image.py keeps next/image out of compiled source),
# and the prebuilt @img/sharp-libvips-* binaries bundle imagequant under
# GPL-3.0-or-later (digithings#96, #244), so the module is deleted from the
# standalone tree here — in the builder, before the runner COPY — because a
# delete in the runner stage would still leave the binaries in a shipped layer.
ARG DIGICHAT_VERSION
RUN VERSION="${DIGICHAT_VERSION:-$(node -p "require('./apps/digichat/package.json').version")}" \
 && printf '%s' "$VERSION" > /tmp/digichat-version \
 && DIGICHAT_VERSION="$VERSION" npm run build --workspace apps/digichat \
 && rm -rf apps/digichat/.next/standalone/node_modules/sharp \
           apps/digichat/.next/standalone/node_modules/@img/sharp-*

FROM node:22-alpine@sha256:1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a AS runner
WORKDIR /app
ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
RUN apk add --no-cache curl
RUN addgroup --system --gid 1001 nodejs && adduser --system --uid 1001 nextjs
# Workspace standalone output mirrors the monorepo: server.js lives at
# apps/digichat/server.js inside the standalone tree.
COPY --from=builder --chown=nextjs:nodejs /app/apps/digichat/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/apps/digichat/.next/static ./apps/digichat/.next/static
COPY --from=builder --chown=nextjs:nodejs /app/apps/digichat/public ./apps/digichat/public
COPY --from=builder --chown=nextjs:nodejs /app/apps/digichat/scripts/trusted-proxy-server.mjs ./apps/digichat/scripts/trusted-proxy-server.mjs
# Drizzle migrations: the standalone server.js chdir()s to its own directory,
# so runMigrate() resolves process.cwd()/drizzle = apps/digichat/drizzle.
# Compose sets DIGICHAT_AUTO_MIGRATE=1, so the folder MUST ship in the image.
COPY --from=builder --chown=nextjs:nodejs /app/apps/digichat/drizzle ./apps/digichat/drizzle
# Operator deploy YAML examples (DIGICHAT_CONFIG_PATH=/app/config/examples/skins/<id>.yaml)
COPY --from=builder --chown=nextjs:nodejs /app/apps/digichat/config /app/config
# Generic-image boundary. This runs in every build path, including a manual
# `az acr build`: an unexpected client asset, config or bundled string fails the
# build instead of reaching a registry.
COPY scripts/check_digichat_image_boundary.mjs ./scripts/check_digichat_image_boundary.mjs
RUN node scripts/check_digichat_image_boundary.mjs --root /app
COPY --from=builder /tmp/digichat-version /etc/digichat-version
ARG DIGICHAT_VERSION
ENV DIGICHAT_VERSION=$DIGICHAT_VERSION
# OCI image annotations: make the image self-describing so an immutable digest
# can be proven back to the commit that built it, without trusting a mutable tag.
# The publish lane passes DIGICHAT_REVISION=<full sha> and DIGICHAT_SOURCE_URL;
# a local `docker build` that omits them still builds (labels come out empty),
# which is why the binding check treats a missing revision as a failure for
# released images rather than for any image. See the private deployment guide.
ARG DIGICHAT_REVISION=""
ARG DIGICHAT_SOURCE_URL="https://github.com/digithings-ai/digithings"
# D-R5-1. Account id is supplied by the operator at push time (H3).
ARG IMAGE_PUSH_REGISTRY=registry.cloudflare.com
ARG IMAGE_PUSH_REPOSITORY=digithings/digichat
LABEL org.digithings.image.registry="${IMAGE_PUSH_REGISTRY}" \
      org.digithings.image.repository="${IMAGE_PUSH_REPOSITORY}" \
      org.opencontainers.image.revision=$DIGICHAT_REVISION \
      org.opencontainers.image.version=$DIGICHAT_VERSION \
      org.opencontainers.image.source=$DIGICHAT_SOURCE_URL
USER nextjs
EXPOSE 3000
ENV PORT=3000
ENV HOSTNAME=0.0.0.0
CMD ["node", "apps/digichat/scripts/trusted-proxy-server.mjs"]
