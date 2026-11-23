import { DIGIQUANT_CHART } from "../../../packages/ui/src/components/finance-charts/chart-scale";

/** Terminal chrome tokens. No accent: ink and grey carry the chrome, colour is
 *  data only (`UP`/`DOWN` on a signed number, `DANGER`/`WARN` on state).
 *
 *  The ground is the terminal's own background. `BG` is `"transparent"`, which
 *  OpenTUI parses to alpha 0 and emits as the default-background reset
 *  (`ESC[49m`), so nothing is painted behind the text. Because that ground can
 *  be black or white, every text tone has a dark-ground and a light-ground
 *  value (the `dark` and `light` token blocks in `packages/ui/design/tokens.css`)
 *  and `detectGround()` picks one from the environment. Hairlines and the wash
 *  are stored as hex because a cell cannot hold alpha; they are the token alpha
 *  composited on the ground the ladder is for.
 */

export type Ground = "dark" | "light";

/** `DIGI_TUI_GROUND=light|dark` wins; else `COLORFGBG` (`fg;bg`, bg 7 or 15 is a
 *  light terminal); else dark. */
export function detectGround(env: Record<string, string | undefined> = process.env): Ground {
  const forced = env.DIGI_TUI_GROUND?.toLowerCase();
  if (forced === "light" || forced === "dark") return forced;
  const bg = Number((env.COLORFGBG ?? "").split(";").pop());
  if (env.COLORFGBG && (bg === 7 || bg === 15)) return "light";
  return "dark";
}

/** White (dark ground) or black (light ground) at `alpha`, composited on that
 *  ground, as `#RRGGBB`. */
export function hairOn(ground: Ground, alpha: number): string {
  const channel = Math.round(ground === "dark" ? 255 * alpha : 255 * (1 - alpha));
  const hex = channel.toString(16).padStart(2, "0").toUpperCase();
  return `#${hex}${hex}${hex}`;
}

/** The dark-ground hairline. Kept for callers that predate the light ground. */
export function hairOnBlack(alpha: number): string {
  return hairOn("dark", alpha);
}

export type Ladder = {
  ink: string;
  soft: string;
  mute: string;
  up: string;
  down: string;
  danger: string;
  warn: string;
  hair: string;
  hairStrong: string;
  wash: string;
};

/** Token values per ground. `dark` is `:root[data-theme="dark"]`, `light` is
 *  `:root[data-theme="light"]`; `up` on dark is the kit chart scale. */
export const LADDERS: Record<Ground, Ladder> = {
  dark: {
    ink: "#ECEEF0",
    soft: "#9AA0A6",
    mute: "#7D8389",
    up: DIGIQUANT_CHART.candleUp,
    down: DIGIQUANT_CHART.candleDown,
    danger: "#E94959",
    warn: "#E0B341",
    hair: hairOn("dark", 0.12),
    hairStrong: hairOn("dark", 0.15),
    wash: hairOn("dark", 0.05),
  },
  light: {
    ink: "#14181B",
    soft: "#5C636A",
    mute: "#666C73",
    up: "#0C7C71",
    down: "#B2452E",
    danger: "#C32232",
    warn: "#8F6220",
    hair: hairOn("light", 0.1),
    hairStrong: hairOn("light", 0.18),
    wash: hairOn("light", 0.05),
  },
};

/** The ground the constants below were resolved for. */
export const GROUND: Ground = detectGround();
const L = LADDERS[GROUND];

/** The terminal's own background: nothing is painted. */
export const BG = "transparent";
/** The one place a paint is mandatory: a box that sits over other cells (the
 *  path palette, the desk list, a hint that shares a rule's row) must occlude
 *  them, and an unpainted space leaves the glyph beneath showing. It is the
 *  ground's own black or white, never a tint. */
export const SOLID = GROUND === "dark" ? "#000000" : "#FFFFFF";
export const INK = L.ink;
export const SOFT = L.soft;
export const MUTE = L.mute;
export const UP = L.up;
export const DOWN = L.down;
export const DANGER = L.danger;
/** Design package `--warn`. The amber the dashboard badge uses for stale. */
export const WARN = L.warn;
export const HAIR = L.hair;
export const HAIR_STRONG = L.hairStrong;
/** Desk wash: the token fill (`--term-fill`, 5%) composited on the ground. */
export const WASH = L.wash;

/** Retired accent. The base theme has none; this is `INK` so the two call sites
 *  outside this change (`pages/pane.tsx`, `app-key.test.tsx`) keep compiling
 *  until their owners drop the import. Do not add new uses. */
export const ACCENT = INK;
