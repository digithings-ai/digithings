/**
 * digivoice terminal tokens. No accent: ink and grey carry the chrome, and the
 * only colour is state (`DANGER`, `WARN`). The ground is the terminal's own
 * background: `BG` is `"transparent"`, which OpenTUI parses to alpha 0 and emits
 * as the default-background reset (`ESC[49m`), so nothing is painted. Because
 * that ground can be black or white, each tone has a dark-ground and a
 * light-ground value (the `dark` and `light` blocks of
 * `packages/ui/design/tokens.css`) and `detectGround()` picks one. One font
 * config: Geist Mono.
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

export type Ladder = {
  ink: string;
  soft: string;
  mute: string;
  hair: string;
  fill: string;
  danger: string;
  warn: string;
};

/** Token values per ground. `ink` is `--term-ink`, `mute` is `--term-mute`;
 *  hair and fill are the `--term-hair` / `--term-fill` alphas composited on
 *  the ground the ladder is for, since a cell cannot hold alpha. */
export const LADDERS: Record<Ground, Ladder> = {
  dark: {
    ink: "#e7eaec",
    soft: "#9aa0a6",
    mute: "#7e858b",
    hair: "#171717",
    fill: "#0d0d0d",
    danger: "#e5533e",
    warn: "#e0b341",
  },
  light: {
    ink: "#1a1e22",
    soft: "#5c636a",
    mute: "#5f656c",
    hair: "#e2e2e2",
    fill: "#f3f3f3",
    danger: "#c32232",
    warn: "#8f6220",
  },
};

/** The ground the constants below were resolved for. */
export const GROUND: Ground = detectGround();
const L = LADDERS[GROUND];

/** The terminal's own background: nothing is painted. */
export const BG = "transparent";
export const INK = L.ink;
export const SOFT = L.soft;
/** `--term-mute`. Was `#6b7177`, which measured 4.03:1 on the dark ground — below
 *  the 4.5:1 floor for terminal body text, and a value no token declares. */
export const MUTE = L.mute;
export const HAIR = L.hair;
export const FILL = L.fill;
export const DANGER = L.danger;
export const WARN = L.warn;

// ASCII Magic marks. No emoji: the direction is half-block ASCII and plain
// monospace glyphs.
export const CURSOR = "▶";
export const MARK = ">";
export const BULLET = "·";
export const SEP = "·";
export const ON = "on";
export const OFF = "off";
export const DOT_LEAD = ".";
