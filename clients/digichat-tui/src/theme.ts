/** digichat thread tokens. Ink-only: no accent, and `DANGER` is the one state
 *  colour. The ground is the terminal's own background: `BG` is
 *  `"transparent"`, which OpenTUI parses to alpha 0 and emits as the
 *  default-background reset (`ESC[49m`), so nothing is painted. Because that
 *  ground can be black or white, each tone has a dark-ground value (the same
 *  hexes as `.digichat-thread` in chat-aui.css) and a light-ground value (the
 *  `light` block of `packages/ui/design/tokens.css`), and `detectGround()` picks
 *  one. */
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

export type Ladder = { ink: string; soft: string; mute: string; hair: string; fill: string; danger: string };

export const LADDERS: Record<Ground, Ladder> = {
  dark: {
    ink: "#eceef0",
    soft: "#9aa0a6",
    mute: "#7e858b",
    hair: "#2a2e33",
    fill: "#101317",
    danger: "#e5533e",
  },
  light: {
    ink: "#14181b",
    soft: "#5c636a",
    mute: "#666c73",
    hair: "#e6e6e6",
    fill: "#f3f3f3",
    danger: "#c32232",
  },
};

/** The ground the constants below were resolved for. */
export const GROUND: Ground = detectGround();
const L = LADDERS[GROUND];

/** The terminal's own background: nothing is painted. */
export const BG = "transparent";
export const INK = L.ink;
export const SOFT = L.soft;
export const MUTE = L.mute;
export const HAIR = L.hair;
export const FILL = L.fill;

/** Danger from `.digichat-thread` (`--danger`). */
export const DANGER = L.danger;

/**
 * Glyphs the web draws as 5×5 cubes. A terminal cell cannot hold that matrix,
 * so each control keeps the cube's meaning: plus, arrow, stop, chevron.
 */
export const USER_MARK = ">";
export const NEW_CHAT = "+";
export const ATTACH = "+";
export const SEND = "↑";
export const STOP = "■";
export const VOICE = "mic";
export const SCROLL = "↓";
export const EXPAND = ">";
export const EXPANDED = "v";
export const EXAMPLE = "◆";
