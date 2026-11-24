/**
 * digivoice key map. One reducer, one state, one effect per key, mirroring the
 * digichat-tui pattern: app.tsx paints state, the reducer decides.
 */
export type Screen =
  | "home"
  | "models"
  | "postprocess"
  | "features"
  | "hotkeys"
  | "hardware"
  | "review"
  | "doctor"
  | "history";

export type UiState = {
  screen: Screen;
  menuIndex: number;
  rowIndex: number;
  note: string;
};

export type KeyIn = { name?: string; ctrl?: boolean; shift?: boolean; sequence?: string };

export type RowKind = "edit" | "toggle" | "cycle" | "back" | "read";
export type Row = { id: string; kind: RowKind };

export type KeyCtx = {
  menu: readonly string[];
  rows: readonly Row[];
};

export type KeyEffect =
  | { type: "quit" }
  | { type: "open"; screen: Screen }
  | { type: "back" }
  | { type: "edit"; id: string }
  | { type: "toggle"; id: string }
  | { type: "cycle"; id: string; delta: number }
  | { type: "read"; id: string }
  | { type: "reload" };

export type KeyResult = { state: UiState; effect: KeyEffect | null };

export type HomeTarget = Screen | "quit";

export const INITIAL_UI: UiState = { screen: "home", menuIndex: 0, rowIndex: 0, note: "" };

/**
 * Menu labels used when the CLI payload is unavailable. These are the same
 * labels as `SETUP_MENU` in `digivoice/src/digivoice/setup.py`, so the rail
 * reads identically with or without a reachable CLI.
 */
export const MENU_FALLBACK: readonly string[] = [
  "Models (STT / TTS)",
  "Post-process (rewrite + auto-route)",
  "Features (paste, banner, detection)",
  "Hotkeys (docs)",
  "Review & save",
  "Doctor (run health checks)",
  "Quit",
];

/**
 * Menu label -> screen. The CLI owns the labels, so routing is by label.
 * The rail used to index a parallel `MENU_SCREENS` array, which silently sent
 * every label after an insertion to its neighbour's pane: with `SETUP_MENU`
 * ("Post-process" at index 1) "Post-process" opened Features and "Hotkeys"
 * opened Hardware. A label with no match now opens nothing, which is visible
 * in a test rather than wrong on screen.
 */
export const LABEL_TARGETS: readonly (readonly [RegExp, HomeTarget])[] = [
  [/^models\b/i, "models"],
  [/^post-?process\b/i, "postprocess"],
  [/^features\b/i, "features"],
  [/^hotkeys\b/i, "hotkeys"],
  [/^hardware\b/i, "hardware"],
  [/^review\b/i, "review"],
  [/^doctor\b/i, "doctor"],
  [/^history\b/i, "history"],
  [/^quit\b/i, "quit"],
];

/** The screen a menu label opens, or null when the label is not wired. */
export function screenForLabel(label: string): HomeTarget | null {
  const text = label.trim();
  for (const [pattern, target] of LABEL_TARGETS) {
    if (pattern.test(text)) return target;
  }
  return null;
}

/** Canonical target order, derived from the fallback labels rather than typed twice. */
export const MENU_SCREENS: readonly HomeTarget[] = MENU_FALLBACK.map((label) => screenForLabel(label) ?? "quit");

/** Rail position for a screen, so Esc lands the highlight on the pane you left. */
export function menuIndexForScreen(screen: Screen, menu: readonly string[]): number {
  const at = menu.findIndex((label) => screenForLabel(label) === screen);
  return at < 0 ? 0 : at;
}

/** CLI `DIGIVOICE_TUI_START`. History and doctor open those screens. The rest open home. */
export function uiFromStart(start: string | undefined): UiState {
  const path = (start ?? "").trim() || "/";
  if (path === "/history" || path.startsWith("/history/")) {
    return { screen: "history", menuIndex: 0, rowIndex: 0, note: "" };
  }
  if (path === "/doctor" || path.startsWith("/doctor/")) {
    const menuIndex = MENU_SCREENS.indexOf("doctor");
    return { screen: "doctor", menuIndex: menuIndex < 0 ? 0 : menuIndex, rowIndex: 0, note: "" };
  }
  return { ...INITIAL_UI };
}

export function nextIndex(index: number, delta: number, length: number): number {
  if (length <= 0) return 0;
  return ((index + delta) % length + length) % length;
}

/**
 * Shift+Tab arrives three ways depending on the terminal and the key protocol:
 * a `backtab` name, the CSI Z sequence, or `tab` with the shift flag set.
 */
function isBacktab(key: KeyIn): boolean {
  return key.name === "backtab" || key.sequence === "\x1b[Z" || (key.name === "tab" && key.shift === true);
}

export function reduceKey(state: UiState, key: KeyIn, ctx: KeyCtx): KeyResult {
  if (key.ctrl) return { state, effect: null };
  const name = key.name ?? "";
  const atHome = state.screen === "home";
  const backtab = isBacktab(key);
  // Tab walks the same list the arrows do; without it the only way through the
  // rail or a pane was the arrow keys, which is not a keyboard path a screen
  // reader or a tab-only user can find.
  const tab = backtab ? -1 : name === "tab" ? 1 : 0;

  if (name === "q") return { state, effect: { type: "quit" } };
  if (name === "r") return { state: { ...state, note: "reloading" }, effect: { type: "reload" } };
  if (name === "h") return { state: { ...state, screen: "history", rowIndex: 0 }, effect: { type: "open", screen: "history" } };

  if (atHome) {
    // An empty payload is the "CLI not reachable" state, where the rail still
    // paints MENU_FALLBACK; Enter has to route the same labels it shows.
    const menu = ctx.menu.length ? ctx.menu : MENU_FALLBACK;
    const length = menu.length;
    if (tab) return { state: { ...state, menuIndex: nextIndex(state.menuIndex, tab, length) }, effect: null };
    if (name === "up" || name === "k") return { state: { ...state, menuIndex: nextIndex(state.menuIndex, -1, length) }, effect: null };
    if (name === "down" || name === "j") return { state: { ...state, menuIndex: nextIndex(state.menuIndex, 1, length) }, effect: null };
    if (name === "return" || name === "enter") {
      const target = screenForLabel(menu[state.menuIndex] ?? "");
      // No target means the CLI grew a label this build does not route. Do not
      // guess a neighbour's pane.
      if (target === null) return { state, effect: null };
      if (target === "quit") return { state, effect: { type: "quit" } };
      return { state: { ...state, screen: target, rowIndex: 0, note: "" }, effect: { type: "open", screen: target } };
    }
    return { state, effect: null };
  }

  // Inside a screen.
  if (tab) {
    const rows = ctx.rows;
    return { state: { ...state, rowIndex: nextIndex(state.rowIndex, tab, Math.max(rows.length, 1)) }, effect: null };
  }
  if (name === "escape" || name === "left") {
    if (name === "left" && state.rowIndex < 0) return { state, effect: null };
    if (name === "left") {
      const row = ctx.rows[state.rowIndex];
      if (row && row.kind === "cycle") return { state, effect: { type: "cycle", id: row.id, delta: -1 } };
    }
    return { state: { ...state, screen: "home", menuIndex: menuIndexForScreen(state.screen, ctx.menu), rowIndex: 0, note: "" }, effect: { type: "back" } };
  }
  const rows = ctx.rows;
  if (name === "up" || name === "k") return { state: { ...state, rowIndex: nextIndex(state.rowIndex, -1, Math.max(rows.length, 1)) }, effect: null };
  if (name === "down" || name === "j") return { state: { ...state, rowIndex: nextIndex(state.rowIndex, 1, Math.max(rows.length, 1)) }, effect: null };
  if (name === "right") {
    const row = rows[state.rowIndex];
    if (row && row.kind === "cycle") return { state, effect: { type: "cycle", id: row.id, delta: 1 } };
    return { state, effect: null };
  }
  if (name === "space") {
    const row = rows[state.rowIndex];
    if (row && (row.kind === "toggle" || row.kind === "cycle")) {
      return { state, effect: row.kind === "toggle" ? { type: "toggle", id: row.id } : { type: "cycle", id: row.id, delta: 1 } };
    }
    return { state, effect: null };
  }
  if (name === "return" || name === "enter") {
    const row = rows[state.rowIndex];
    if (!row) return { state, effect: null };
    if (row.kind === "back") {
      return { state: { ...state, screen: "home", menuIndex: menuIndexForScreen(state.screen, ctx.menu), rowIndex: 0 }, effect: { type: "back" } };
    }
    if (row.kind === "edit") return { state, effect: { type: "edit", id: row.id } };
    if (row.kind === "toggle") return { state, effect: { type: "toggle", id: row.id } };
    if (row.kind === "cycle") return { state, effect: { type: "cycle", id: row.id, delta: 1 } };
    return { state, effect: { type: "read", id: row.id } };
  }
  return { state, effect: null };
}
