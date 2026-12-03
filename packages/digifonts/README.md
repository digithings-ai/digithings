# @digithings-ai/digifonts

Vendored type for every digithings surface. One token, `digimono`, names the mono
face; change it in `src/index.ts` and in the loader below, and every surface follows.

| Token                 | Face                 | Files                                                                                                    | Used by                                                                                                               |
| --------------------- | -------------------- | -------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| `digimono`            | OpenMono v1.001      | `fonts/openmono/woff2` (300, 400, 400i, 500, 600, 700, 700i), `fonts/openmono/ttf` (400, 400i, 500, 700) | every web surface via `packages/ui/design/fonts.ts`; static HTML via `digimono.css`; decks and documents via the TTFs |
| `digimono` (terminal) | OpenMono Nerd v1.001 | `fonts/openmono-nerd/ttf` (400, 400i, 700, 700i)                                                         | TUIs: install it as the terminal font                                                                                 |

Geist Sans stays the sans pairing where a surface uses one. OpenMono's defaults
stay on, ligatures included.

## Source

- OpenMono 1.001: https://github.com/anomalyco/openmono/releases/tag/v1.001
  (`OpenMono-1.001.zip`, SHA-256 `9432b508cb1e7a839262616e6967c58cdafcf18d1ef6dba46d11ac3695637477`;
  `OpenMonoNerd-1.001.zip`, SHA-256 `1ce41fc09ec180244ecc1c15d01da2b755fe49128c47964b8a23e7631dc0e667`).
  Site: https://openmono.com/
- The files are unmodified. `fonts/SHA256SUMS` lists each one.
- Width and condensed cuts, other weights and the Kinky build are not vendored;
  take them from the release if a surface needs them.

## Licence

SIL Open Font License 1.1: `fonts/openmono/OFL.txt` and `fonts/openmono-nerd/OFL.txt`.

    Copyright (c) 2015-2026, Renzhi Li (aka. Belleve Invis, belleve@typeof.net)
    Copyright (c) 2025, Ahmed Hatem (https://github.com/ahatem).
    Copyright (c) 2026, Anomaly.

OpenMono Nerd adds the Nerd Fonts icon sets. Their licences are in
`fonts/openmono-nerd/licenses/`, and `fonts/openmono-nerd/NERD-FONTS.md` describes the patch.

The family name in the font files stays "OpenMono". `digimono` is a config token
in this repo, not a renamed or modified font. OpenMono is made by Anomaly; its use
here does not imply any endorsement by Anomaly.

## Terminals

TUIs cannot load a font; the terminal owns it. Install
`fonts/openmono-nerd/ttf/*.ttf` and set the terminal face to "OpenMono Nerd"
(or "OpenMono" without icons).
