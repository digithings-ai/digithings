// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  applyDocumentTheme,
  matchThemeStep,
  nextThemeStep,
  PALETTE_IDS,
  readPaintedTheme,
  readThemeState,
  resolveTheme,
  themeCycle,
} from "./apply-theme";

beforeEach(() => {
  const store = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, String(v)),
    removeItem: (k: string) => void store.delete(k),
    clear: () => store.clear(),
  });
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.removeAttribute("data-palette");
  document.documentElement.removeAttribute("data-theme-default");
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("theme cycle", () => {
  it("is default dark, default light, then each palette dark and light", () => {
    const steps = themeCycle();
    // 2 default steps + every registered palette in both themes.
    expect(steps).toHaveLength(2 + PALETTE_IDS.length * 2);
    expect(steps.slice(0, 4).map((s) => s.id)).toEqual([
      "default:dark",
      "default:light",
      `${PALETTE_IDS[0]}:dark`,
      `${PALETTE_IDS[0]}:light`,
    ]);
    expect(new Set(steps.map((s) => s.id)).size).toBe(steps.length);
  });

  it("steps from a palette to the next and wraps to default dark", () => {
    const last = PALETTE_IDS[PALETTE_IDS.length - 1];
    expect(nextThemeStep("dark", PALETTE_IDS[0], "dark").id).toBe(`${PALETTE_IDS[0]}:light`);
    expect(nextThemeStep("light", PALETTE_IDS[0], "light").id).toBe(`${PALETTE_IDS[1]}:dark`);
    expect(nextThemeStep("light", last, "light").id).toBe("default:dark");
  });

  it("auto matches the resolved mode", () => {
    expect(matchThemeStep("auto", "default", "light").id).toBe("default:light");
  });
});

describe("applyDocumentTheme", () => {
  it("persists a choice, and repaints without writing when asked", () => {
    applyDocumentTheme("light", "nord");
    expect(localStorage.getItem("dt-theme")).toBe("light");
    expect(localStorage.getItem("dt-palette")).toBe("nord");
    localStorage.clear();
    applyDocumentTheme("dark", "dracula", undefined, { persist: false });
    expect(readPaintedTheme()).toEqual({ resolved: "dark", palette: "dracula" });
    expect(localStorage.getItem("dt-theme")).toBeNull();
    expect(localStorage.getItem("dt-palette")).toBeNull();
  });

  it("honors data-theme-default when no preference is stored, ignoring dark OS, while keeping explicit choices", () => {
    // System dark OS
    vi.stubGlobal(
      "matchMedia",
      () => ({ matches: false }) as unknown as MediaQueryList,
    );
    // Without data-theme-default, OS dark wins (unchanged default).
    expect(resolveTheme("auto", false)).toBe("dark");
    expect(readThemeState(localStorage, false).resolved).toBe("dark");

    // With data-theme-default="light" (e.g. synthetic-oem trial), light wins over dark OS.
    document.documentElement.setAttribute("data-theme-default", "light");
    expect(resolveTheme("auto", false, "light")).toBe("light");
    expect(readThemeState(localStorage, false).resolved).toBe("light");
    expect(applyDocumentTheme("auto", "github", document, { persist: false })).toBe("light");
    expect(readPaintedTheme()).toEqual({ resolved: "light", palette: "github" });

    // An explicit user choice of dark persists and wins over data-theme-default.
    expect(applyDocumentTheme("dark", "github", document)).toBe("dark");
    expect(localStorage.getItem("dt-theme")).toBe("dark");
    expect(localStorage.getItem("dt-palette")).toBe("github");
    expect(readThemeState(localStorage, false).resolved).toBe("dark");
  });
});
