# npm publish / unpublish (Chris)

Agents maintain `package.json` flags and this checklist. Only Chris runs `npm publish` / `npm unpublish`.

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

## Unpublish when mirrors have caught up

After Waves A–E land on GitHub `develop` and consumers use the umbrella names, **deprecate then unpublish** these orphan registry names (exact list may vary by what was ever published):

| Orphan npm name | Replacement |
|-----------------|-------------|
| `@digithings-ai/design` | `@digithings-ai/ui/design/*` |
| `@digithings-ai/hero-banner` | `@digithings-ai/ui/hero-banner` (+ `./definitions`, `./web`) |
| `@digithings-ai/digichat-ui` | `@digithings-ai/ui/digichat-ui` (+ style subpaths) |
| `@digithings-ai/tui-frame` | workspace-only (do not republish) |
| `@digithings-ai/contract` (if it existed) | `@digiquant-io/contract` |

Legacy `@digithings/*` or `@digiquant/contract` scopes on npm, if any versions exist, follow the same replacement column.

### Pre-flight

- [ ] Confirm GitHub `develop` matches forge stack through Wave E
- [ ] Split-repo cutover PRs (R3/R4) bumped to umbrella imports (optional before unpublish)
- [ ] `npm view <name> versions` for each orphan — note last version to unpublish
- [ ] Publish (or republish) `@digithings-ai/ui`, `@digithings-ai/catalog`, `@digiquant-io/contract` **before** removing orphans consumers might still resolve
- [ ] Confirm no public package still depends on a name you are about to unpublish (`npm view <pkg> dependencies`)

### Unpublish (per package, when ready)

```bash
# Example — run only after the replacement is live on npm
npm unpublish @digithings-ai/design --force   # only if no external consumers remain
```

Use npm deprecation (`npm deprecate <pkg>@<range> "use @digithings-ai/ui/design/*"`) as a softer step before full unpublish.
