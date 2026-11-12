# npm publish / unpublish (Chris)

Agents maintain `package.json` flags and this checklist. Only Chris runs `npm publish` / `npm unpublish`.

## Public packages (publish these at EOY)

| Registry name | Workspace path |
|---------------|----------------|
| `@digithings-ai/ui` | `packages/ui` |
| `@digithings-ai/catalog` | `packages/catalog` |
| `@digiquant-io/contract` | `packages/contract` |

Subpath map for the umbrella UI release: [`README.md`](README.md#subpath-map).

## Workspace-only (never publish)

`private: true` — includes `@digithings-ai/perf-math`, `tui-frame`, `surface-config`, `durable-object-reconnect`, and all `apps/*` / `clients/*`.

## Unpublish when mirrors have caught up

After Waves A–E land on GitHub `develop` and consumers use the umbrella names, **deprecate then unpublish** these orphan registry names (exact list may vary by what was ever published):

| Orphan npm name | Replacement |
|-----------------|-------------|
| `@digithings-ai/design` | `@digithings-ai/ui/design/*` |
| `@digithings-ai/hero-banner` | `@digithings-ai/ui/hero-banner` (+ `./definitions`, `./web`) |
| `@digithings-ai/digichat-ui` | `@digithings-ai/ui/digichat-ui` (+ style subpaths) |
| `@digithings-ai/tui-frame` | workspace-only (do not republish) |
| `@digithings-ai/perf-math` | workspace-only; live KPI math may move external (separate thread) |
| `@digithings-ai/contract` (if it existed) | `@digiquant-io/contract` |

Legacy `@digithings/*` or `@digiquant/contract` scopes on npm, if any versions exist, follow the same replacement column.

### Pre-flight

- [ ] Confirm GitHub `develop` matches forge stack through Wave E
- [ ] Split-repo cutover PRs (R3/R4) bumped to umbrella imports (optional before unpublish)
- [ ] `npm view <name> versions` for each orphan — note last version to unpublish
- [ ] Publish (or republish) `@digithings-ai/ui`, `@digithings-ai/catalog`, `@digiquant-io/contract` **before** removing orphans consumers might still resolve

### Unpublish (per package, when ready)

```bash
# Example — run only after the replacement is live on npm
npm unpublish @digithings-ai/design --force   # only if no external consumers remain
```

Use npm deprecation (`npm deprecate <pkg>@<range> "use @digithings-ai/ui/design/*"`) as a softer step before full unpublish.
