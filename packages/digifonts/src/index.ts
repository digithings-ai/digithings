/**
 * digimono: the one mono config token for every digithings surface.
 *
 * Swap the face here and every surface follows: the Next.js loader in
 * `packages/ui/design/fonts.ts`, the CSS stacks in `packages/ui/design/tokens.css`,
 * the tearsheet in `digiquant/src/digiquant/fonts.py`, and the TUI READMEs.
 *
 * The face is OpenMono v1.001 by Anomaly (SIL OFL 1.1). The family name inside
 * the font files stays "OpenMono"; `digimono` is our token name only and is not
 * a renamed font. No endorsement by Anomaly is implied.
 */
export const digimono = {
  /** Family name as the font files declare it. */
  family: "OpenMono",
  /** Terminal build with Nerd Fonts icons, one cell wide. */
  terminalFamily: "OpenMono Nerd",
  version: "1.001",
  /** The CSS custom property the shared Next.js loader sets on <html>. */
  cssVariable: "--font-mono-face",
  /** OpenMono's defaults, ligatures included, stay on. */
  ligatures: true,
} as const;

/**
 * The fallback chain behind the face. OpenMono covers U+25B8, U+25BE and U+2318,
 * which Geist Mono lacked, but the chain stays a real one for machines that
 * never load the web font.
 */
export const DIGIMONO_FALLBACK =
  'ui-monospace, "SF Mono", Menlo, Consolas, "DejaVu Sans Mono", "Segoe UI Symbol", monospace';

export const DIGIMONO_STACK = `"${digimono.family}", ${DIGIMONO_FALLBACK}`;
