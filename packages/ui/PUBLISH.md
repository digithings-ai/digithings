# npm publish / unpublish (Chris)

Agents maintain `package.json` flags and this checklist. Only Chris runs `npm publish` / `npm unpublish`.

## Forgejo registry (LAN) status

> **Superseded (2026-11-23):** the 2026-11-15 authorization below named
> `@digithings-ai/ui@0.2.0`; the release line is now `0.1.0` for every package
> (see the dated note below and `packages/ui/package.json`). Kept for history.

On 2026-11-15 Chris authorized publishing the umbrella set to the LAN Forgejo
npm registry (`digithings-ai` owner): `@digithings-ai/ui@0.2.0`,
`@digithings-ai/catalog@0.1.1` and `@digiquant-io/contract@0.1.0`. npmjs is
unchanged: the checklist below still applies there.

`@digithings-ai/perf-math@0.1.0` is already on the Forgejo registry and must stay
there: ui 0.2.0 and contract 0.1.0 both pin it, and `private: true` blocks any
new publish from this tree. Consumers that install from the LAN registry map the
scopes in their own `.npmrc` (or lockfile `resolved` URLs), e.g.
`@digithings-ai:registry=http://<forge>/api/packages/digithings-ai/npm/` and the
same for `@digiquant-io`.

Since 2026-11-23 the release line is `0.1.0` for every package: nothing is public
yet, so a changed package **replaces** its existing `0.1.0` in the LAN registry —
delete that version, then publish `0.1.0` again (replace in place).

### Replace a served version in place (LAN Forgejo registry)

Versions stay at `0.1.0` until the first public release: do not bump to iterate.
Chris runs every step (agents never run `npm publish` / `npm unpublish`).

1. On `develop` at the release commit: `cd packages/ui && npm pack --pack-destination <scratch>`.
2. Record the tarball: `shasum -a 256 <file>.tgz`, `shasum -a 512 <file>.tgz` and the commit
   (`git rev-parse HEAD`). Keep them with the release evidence. The served `0.1.0` that
   predates this has no provenance (sha256 `40d1dc67…`, 872,174 B); the new record is the
   provenance going forward.
3. Delete the served version: Forgejo Packages UI (owner `digithings-ai` → package → `0.1.0` →
   Delete), or `DELETE /api/v1/packages/digithings-ai/npm/<name>/0.1.0` (listed in the instance
   swagger; scoped names need their URL-encoded form). `npm unpublish <name>@0.1.0 --registry <forge npm url>`
   is the CLI equivalent.
4. Publish the exact recorded tarball: `npm publish <file>.tgz --registry <forge npm url>`. A `409`
   conflict means the delete did not take effect; retry step 3, do not bump the version.
5. Verify: `npm view <name>@0.1.0 dist.integrity` matches the recorded tarball's sha512.

Forgejo allows deleting a package version, so the same version can be uploaded again.
Re-upload of a deleted version has not been exercised from this tree. Consumers holding a
lockfile `integrity` for the old `0.1.0` get `EINTEGRITY` until they refresh it.

## Public packages (publish these at EOY)

| Registry name | Workspace path |
|---------------|----------------|
| `@digithings-ai/ui` | `packages/ui` |
| `@digithings-ai/catalog` | `packages/catalog` |
| `@digiquant-io/contract` | `packages/contract` |

Subpath map for the umbrella UI release: [`README.md`](README.md#subpath-map).

## Workspace-only (never publish from this repo)

`private: true` — includes `@digithings-ai/perf-math`, `tui-frame`, `surface-config`, `durable-object-reconnect`, and all `apps/*` / `clients/*`.

`private: true` only stops a **new** publish from this tree. It does not remove an
existing registry copy.

### Keep `@digithings-ai/perf-math` on the registry

Do **not** unpublish `@digithings-ai/perf-math` while `@digithings-ai/ui` and
`@digiquant-io/contract` still declare `"@digithings-ai/perf-math": "…"`. An
unpublish breaks later installs of those public packages. Leave the registry
copy until the Nautilus / KPI-math thread removes those dependencies.

Wave E marks perf-math `private: true` in-tree (flag-only). ui and contract pin
`0.1.0`, which stays on the registry.

## Orphans when mirrors have caught up

After Waves A–E land on GitHub `develop` and consumers use the umbrella names:

| Orphan npm name | Action | Replacement |
|-----------------|--------|-------------|
| `@digithings-ai/design` | **deprecate only — do not unpublish** | `@digithings-ai/ui/design/*` |
| `@digithings-ai/hero-banner` | **deprecate only — do not unpublish** | `@digithings-ai/ui/hero-banner` (+ `./definitions`, `./web`) |
| `@digithings-ai/digichat-ui` | deprecate; unpublish only after `npm view` shows no dependents | `@digithings-ai/ui/digichat-ui` (+ style subpaths) |
| `@digithings-ai/tui-frame` | deprecate; unpublish only after dependents check | workspace-only (do not republish) |
| `@digithings-ai/contract` (`0.0.0-stage`, `0.1.0` on npm) | deprecate then unpublish when clear | `@digiquant-io/contract` |

Why design / hero-banner stay published (deprecate only): the current
`@digithings-ai/ui@0.1.0` manifest (`packages/ui/package.json`) lists only
`@digithings-ai/perf-math@0.1.0` as a digithings dependency — design and
hero-banner are no longer dependencies. npm refuses to unpublish a package that
is a dependency of another published package, so this blocks `perf-math`, not
design/hero-banner; those two stay published as a conservative deprecate-only choice.

Legacy `@digithings/*` or `@digiquant/contract` scopes on npm, if any versions exist, follow the same replacement column.

### Pre-flight

- [ ] Confirm GitHub `develop` matches forge stack through Wave E
- [ ] **Create the `@digiquant-io` npm org** (scope is E404 today; required before first `contract` publish)
- [ ] **Confirm `@digithings-ai/ui` is at `0.1.0` before publish** — `0.1.0` is already on the LAN registry; replace it in place with the steps in [Replace a served version in place](#replace-a-served-version-in-place-lan-forgejo-registry)
- [ ] **Replace `@digithings-ai/catalog@0.1.0` in place** — Wave E changed its contents; the LAN registry takes a re-upload only after the served version is deleted, and the version stays `0.1.0` (no bump) until the public release
- [ ] Split-repo cutover PRs (R3/R4) bumped to umbrella imports (optional before deprecate)
- [ ] `npm view <name> versions` / `dependencies` for each orphan — note what still points at them
- [ ] Publish `@digithings-ai/ui@0.1.0`, `@digithings-ai/catalog`, `@digiquant-io/contract` **before** deprecating orphans
- [ ] Confirm no public package still depends on a name you are about to unpublish (`npm view <pkg> dependencies`)

### Deprecate (preferred for design / hero-banner)

Deprecate **every** published version (including `0.0.0-stage` if present), not only `0.1.0`:

```bash
npm deprecate "@digithings-ai/design@*" "use @digithings-ai/ui/design/*"
npm deprecate "@digithings-ai/hero-banner@*" "use @digithings-ai/ui/hero-banner"
npm deprecate "@digithings-ai/digichat-ui@*" "use @digithings-ai/ui/digichat-ui"
npm deprecate "@digithings-ai/contract@*" "use @digiquant-io/contract"
```

This file is a **repo checklist** (not shipped in the npm tarball); follow it from the monorepo, not from npmjs.com package pages.

### Unpublish (only when dependents are gone)

```bash
# Example — never for design/hero-banner while ui@0.1.0 remains on the registry
npm unpublish @digithings-ai/digichat-ui --force   # only if no dependents remain
```
