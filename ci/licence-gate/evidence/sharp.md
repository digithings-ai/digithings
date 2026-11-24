# sharp / @img/sharp-libvips — not shipped (Tier C if it ever were)

Decision: Chris, 2026-11-24 (via Manager) — **drop `sharp` from the shipped image**.
Tracked on digithings#96.

## What sharp is here

Nothing in this repository declares `sharp`. It enters as an **optional dependency of
`next@16`** (`sharp@^0.35.5` in next's `optionalDependencies`), which is why
`package-lock.json` still lists it and the ten `@img/sharp-libvips-*` platform packages:
npm records optional dependencies in the lock regardless of whether they are installed.
No manifest edit removes a transitive optional dependency, so the lock entries stay.

## Why it cannot ship

The prebuilt `@img/sharp-libvips-*` binaries statically embed `imagequant 2.4.1`, which is
**GPL-3.0-or-later** and therefore `tier_c_restricted`. Measured on the pinned darwin-arm64
artifact:

- `otool -L package/lib/libvips-cpp.8.18.7.dylib` lists only the dylib itself — no dynamic
  link to external libvips libraries.
- `strings` contains `liq_attr` and `image quantisation with imagequant: true`.
- `package/versions.json` pins `imagequant 2.4.1`, with glib 2.90.0 / pango 1.58.2 /
  rsvg 2.63.2 / fribidi 1.0.17 compiled in.

This is why the earlier Tier B acceptance was withdrawn: `psycopg-binary` could be accepted
as Tier B because `psycopg.md` measured its bundle and found nothing GPL in it. This artifact
bundles GPL.

## What ships instead

- The in-repo image build runs `npm ci --workspace apps/digichat --include-workspace-root` with
  no `--omit=optional` (`apps/digichat/Dockerfile:22`), so the standalone trace does carry
  `sharp` and `@img/sharp-*`; the builder stage then deletes exactly those standalone copies
  after `next build` (`:56-57`), and the runner copies only the standalone tree, so none reaches
  the shipped image. A publish config outside this repository may instead pass `--omit=optional`.
- `apps/digichat/next.config.ts` and `apps/digiweb/next.config.mjs` set
  `images: { unoptimized: true }`, so the optimiser path can never be reached.
- `tests/scripts/test_no_next_image.py` fails the suite if a `next/image` import appears in
  compiled application source — static `from`/`require` and dynamic `import()` forms. Two
  scopes are outside it on purpose: `apps/digichat/reference/**` (excluded from the build by
  `apps/digichat/tsconfig.json`) and `*.test.*` files, which are never shipped. A future app
  that compiles a `reference/` directory would need that skip narrowed.

## Artifact identity (each verified against its `package-lock.json` integrity)

| package | bytes | sha256 |
|---|---|---|
| `@img/sharp-libvips-darwin-arm64@1.3.4` | 8341921 | `e8350e62344d027995ef46cdd97a5ea1c88bc54ab82ab8c3fcb0c076d839675f` |
| `@img/sharp-libvips-darwin-x64@1.3.4` | 8936495 | `02a59a80669f0459…` |
| `@img/sharp-libvips-linux-arm@1.3.4` | 7082055 | `782aa1175daff0e9…` |
| `@img/sharp-libvips-linux-arm64@1.3.4` | 8485392 | `495e6c63c797c6b0…` |
| `@img/sharp-libvips-linux-ppc64@1.3.4` | 8274142 | `f4efe2825b01d38f…` |
| `@img/sharp-libvips-linux-riscv64@1.3.4` | 7585547 | `79353a1a045bd02a…` |
| `@img/sharp-libvips-linux-s390x@1.3.4` | 7312373 | `e5a15f7f675b0719…` |
| `@img/sharp-libvips-linux-x64@1.3.4` | 8219515 | `e371cb713fc8822c…` |
| `@img/sharp-libvips-linuxmusl-arm64@1.3.4` | 8526011 | `d98395f7aa0f73e5…` |
| `@img/sharp-libvips-linuxmusl-x64@1.3.4` | 8269018 | `c6312802c1651145…` |
| `sharp@0.35.5` | 214749 | `3b6bbbe6b308f5c3…` |

Full 64-character hashes are recorded in `licence-policy.json` `not_shipped`. Every one
recomputed to the `sha512` integrity pinned in the lockfile.

## Residual

The lockfile keeps the optional entries, and `npm ci` installs the one that matches the build
platform. Since digithings#367 the in-repo build deletes the standalone copies in the builder
stage, so the shipped image is clean whatever the lockfile says; the published-image build, which
lives outside this repository, may rely on `--omit=optional` instead. What protects this
repository is that deletion plus `tests/scripts/test_no_next_image.py`, not the flag — the
image-SBOM gate described in POLICY.md is deferred to the release lane.
