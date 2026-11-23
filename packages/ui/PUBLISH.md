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
- [ ] **Confirm `@digithings-ai/ui` is at `0.1.0` before publish** — `0.1.0` is already on the LAN registry, so republishing means deleting that version and publishing `0.1.0` again (replace in place)
- [ ] **Bump `@digithings-ai/catalog` before republish** — Wave E changed its contents, so npm will reject republishing `0.1.0` (pick `0.1.1` or `0.2.0`)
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
