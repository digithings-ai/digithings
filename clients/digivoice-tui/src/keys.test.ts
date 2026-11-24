import { expect, test } from "bun:test";
import { INITIAL_UI, type KeyCtx, MENU_FALLBACK, MENU_SCREENS, menuIndexForScreen, nextIndex, reduceKey, screenForLabel, uiFromStart } from "./keys";

const ctx: KeyCtx = {
  menu: MENU_FALLBACK,
  rows: [
    { id: "stt_model", kind: "edit" },
    { id: "rewrite_enabled", kind: "toggle" },
    { id: "banner_position", kind: "cycle" },
    { id: "back", kind: "back" },
  ],
};

test("uiFromStart opens history and doctor and leaves the rest on home", () => {
  expect(uiFromStart("/history").screen).toBe("history");
  expect(uiFromStart("/history/last").screen).toBe("history");
  expect(uiFromStart("/doctor").screen).toBe("doctor");
  expect(uiFromStart("/doctor").menuIndex).toBe(MENU_SCREENS.indexOf("doctor"));
  expect(uiFromStart("/settings").screen).toBe("home");
  expect(uiFromStart("/system").screen).toBe("home");
  expect(uiFromStart("/system/logs").screen).toBe("home");
  expect(uiFromStart(undefined)).toEqual(INITIAL_UI);
});

test("nextIndex wraps both ways", () => {
  expect(nextIndex(0, -1, 5)).toBe(4);
  expect(nextIndex(4, 1, 5)).toBe(0);
  expect(nextIndex(0, 1, 0)).toBe(0);
});

test("q quits from anywhere", () => {
  expect(reduceKey(INITIAL_UI, { name: "q" }, ctx).effect).toEqual({ type: "quit" });
});

test("home moves the menu and opens a screen", () => {
  const down = reduceKey(INITIAL_UI, { name: "down" }, ctx);
  expect(down.state.menuIndex).toBe(1);
  const open = reduceKey(INITIAL_UI, { name: "return" }, ctx);
  expect(open.state.screen).toBe("models");
  expect(open.effect).toEqual({ type: "open", screen: "models" });
});

test("the last menu entry is Quit", () => {
  expect(MENU_SCREENS[6]).toBe("quit");
  const state = { ...INITIAL_UI, menuIndex: 6 };
  expect(reduceKey(state, { name: "enter" }, ctx).effect).toEqual({ type: "quit" });
});

// Regression: the rail used to index MENU_SCREENS positionally while the labels
// came from the CLI's SETUP_MENU, which lists "Post-process" at index 1. Enter on
// "Post-process" therefore opened Features, and Enter on "Hotkeys" opened
// Hardware. Routing is by label now, so a label can only open its own pane.
test("menu labels route by name, not by position", () => {
  const at = (label: string) => MENU_FALLBACK.indexOf(label);
  const enter = (label: string) => reduceKey({ ...INITIAL_UI, menuIndex: at(label) }, { name: "enter" }, ctx);

  expect(enter("Post-process (rewrite + auto-route)").state.screen).toBe("postprocess");
  expect(enter("Hotkeys (docs)").state.screen).toBe("hotkeys");
  expect(enter("Review & save").state.screen).toBe("review");
  // A CLI that lists Hardware still reaches it, without shifting its neighbours.
  const withHardware = { ...ctx, menu: [...MENU_FALLBACK, "Hardware recommendations"] };
  expect(reduceKey({ ...INITIAL_UI, menuIndex: MENU_FALLBACK.length }, { name: "enter" }, withHardware).state.screen).toBe("hardware");
  // The same labels in a different order still open their own pane.
  const reordered = { ...ctx, menu: ["Doctor (run health checks)", "Models (STT / TTS)", "Quit"] };
  expect(reduceKey({ ...INITIAL_UI, menuIndex: 0 }, { name: "enter" }, reordered).state.screen).toBe("doctor");
  expect(reduceKey({ ...INITIAL_UI, menuIndex: 2 }, { name: "enter" }, reordered).effect).toEqual({ type: "quit" });
});

test("a menu label with no screen opens nothing", () => {
  const unknown = { ...ctx, menu: ["Telemetry (new)"] };
  const result = reduceKey({ ...INITIAL_UI, menuIndex: 0 }, { name: "enter" }, unknown);
  expect(result.effect).toBeNull();
  expect(result.state.screen).toBe("home");
});

test("Enter routes the fallback rail when the CLI payload is empty", () => {
  // The rail paints MENU_FALLBACK while the CLI is unreachable, so the reducer
  // must route what it shows rather than an empty menu.
  const empty = { ...ctx, menu: [] as string[] };
  const onPost = { ...INITIAL_UI, menuIndex: 1 };
  expect(reduceKey(onPost, { name: "enter" }, empty).state.screen).toBe("postprocess");
});

test("screenForLabel covers every CLI label and rejects noise", () => {
  expect(screenForLabel("Post-process (rewrite + auto-route)")).toBe("postprocess");
  expect(screenForLabel("postprocess")).toBe("postprocess");
  expect(screenForLabel("Models (STT / TTS)")).toBe("models");
  expect(screenForLabel("Features (paste, banner, detection)")).toBe("features");
  expect(screenForLabel("Quit")).toBe("quit");
  expect(screenForLabel("Telemetry")).toBeNull();
});

test("escape returns to home and leaves the rail on the pane it came from", () => {
  const inScreen = { ...INITIAL_UI, screen: "hotkeys" as const };
  const back = reduceKey(inScreen, { name: "escape" }, ctx);
  expect(back.state.screen).toBe("home");
  expect(back.effect).toEqual({ type: "back" });
  expect(back.state.menuIndex).toBe(MENU_FALLBACK.indexOf("Hotkeys (docs)"));
  expect(menuIndexForScreen("hotkeys", MENU_FALLBACK)).toBe(3);
  expect(menuIndexForScreen("postprocess", MENU_FALLBACK)).toBe(1);
});

test("tab moves forward and shift+tab back, wrapping in both lists", () => {
  const last = MENU_FALLBACK.length - 1;
  expect(reduceKey(INITIAL_UI, { name: "tab" }, ctx).state.menuIndex).toBe(1);
  expect(reduceKey({ ...INITIAL_UI, menuIndex: last }, { name: "tab" }, ctx).state.menuIndex).toBe(0);
  expect(reduceKey(INITIAL_UI, { name: "tab", sequence: "\x1b[Z" }, ctx).state.menuIndex).toBe(last);
  expect(reduceKey(INITIAL_UI, { name: "backtab" }, ctx).state.menuIndex).toBe(last);
  expect(reduceKey(INITIAL_UI, { name: "tab", shift: true }, ctx).state.menuIndex).toBe(last);

  const inScreen = { ...INITIAL_UI, screen: "models" as const, rowIndex: 3 };
  expect(reduceKey(inScreen, { name: "tab" }, ctx).state.rowIndex).toBe(0);
  expect(reduceKey(inScreen, { name: "backtab" }, ctx).state.rowIndex).toBe(2);
});

test("enter acts on the highlighted row by kind", () => {
  const base = { ...INITIAL_UI, screen: "models" as const };
  expect(reduceKey({ ...base, rowIndex: 0 }, { name: "return" }, ctx).effect).toEqual({ type: "edit", id: "stt_model" });
  expect(reduceKey({ ...base, rowIndex: 1 }, { name: "return" }, ctx).effect).toEqual({ type: "toggle", id: "rewrite_enabled" });
  expect(reduceKey({ ...base, rowIndex: 3 }, { name: "return" }, ctx).effect).toEqual({ type: "back" });
});

test("right and space cycle, space toggles", () => {
  const base = { ...INITIAL_UI, screen: "models" as const };
  expect(reduceKey({ ...base, rowIndex: 2 }, { name: "right" }, ctx).effect).toEqual({ type: "cycle", id: "banner_position", delta: 1 });
  expect(reduceKey({ ...base, rowIndex: 1 }, { name: "space" }, ctx).effect).toEqual({ type: "toggle", id: "rewrite_enabled" });
});

test("h opens history, r reloads", () => {
  expect(reduceKey(INITIAL_UI, { name: "h" }, ctx).effect).toEqual({ type: "open", screen: "history" });
  expect(reduceKey(INITIAL_UI, { name: "r" }, ctx).effect).toEqual({ type: "reload" });
});
