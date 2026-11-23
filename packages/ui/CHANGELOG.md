# Changelog

Hand-maintained: `release-please-config.json` covers `apps/digichat` only, so
`@digithings-ai/ui` versions are bumped by hand. Earlier versions are in git
history (0.3.0 at `080b92cb`, 0.2.0 at `0a89313a`); this file starts at 0.4.0.

## 0.4.0 — 2026-11-23

Minor: the token canon changed shape. Consumers pinned to 0.3.0 keep the old
grounds and the retired base accent until they move.

### Changed — tokens and grounds

- **Pure grounds.** Dark is `--bg: #000000` with `--surface: #101214` /
  `--surface-2: #16181C`; light is `--bg: #FFFFFF` with `#F5F5F7` / `#EDEDF0`.
  Elevation now steps away from the ground in both themes, and hairlines are
  untinted in light (`--hair` stepped up to `rgba(255,255,255,.12)` in dark).
- **Base accent retired.** The bare `:root` accent placeholder is gone and both
  themes resolve `--accent` to `--ink`, so base chrome is ink-only (white, grey,
  black). Module livery stays scoped to its own `.accent-<module>` class and
  never colours base chrome; the light theme gains the three missing livery
  overrides (`--accent-digillm` / `-digichat` / `-digibot`) at >= 4.5:1 on white.
- **Money stays fenced off.** `--up` / `--down` remain literals used only for
  signed financial reads, and the status roles (`--status-open` / `-add` /
  `-trim` / `-exit` / `-closed`) stay distinct from `--accent`.
- `themeInit` and `apply-theme` no longer fall back to near-black / near-white
  defaults for the browser `theme-color` meta.
- `design/tokens.ts` regenerated from `tokens.css`; the status-tokens contract
  test asserts the retirement instead of a hex accent.
- DataTap palette tokens aligned with the datatap.stream editorial colours, with
  the palette list kept in sync.

### Added

- DataTap status bar: agent slot, agent-surface counts and usage text.

### Fixed

- Chat embed: one-canvas column for palette tenants; trial palette skin,
  `providerLabel` and caret accent.
- PUBLISH.md pre-flight aligned with the current version.
