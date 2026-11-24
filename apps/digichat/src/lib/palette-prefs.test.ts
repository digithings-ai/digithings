// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { THEME_CHANGE_EVENT } from "@digithings-ai/ui/theme";

import {
  applyDeployedPalette,
  applyDeploymentThemePolicy,
  applyThemeModeKeepingPalette,
  buildDeploymentThemeScript,
  readEffectiveThemeState,
  resolveDeploymentTheme,
  type DeploymentThemePolicy,
} from "./palette-prefs";
import { themeColorFor } from "@digithings-ai/ui/theme";

describe("deployment palette default", () => {
  let store: Map<string, string>;
  beforeEach(() => {
    store = new Map();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, String(v)),
      removeItem: (k: string) => void store.delete(k),
      clear: () => store.clear(),
      key: (i: number) => [...store.keys()][i] ?? null,
      get length() {
        return store.size;
      },
    });
    document.documentElement.setAttribute("data-theme", "dark");
    document.documentElement.removeAttribute("data-palette");
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("paints the deployment palette without writing storage, and tells the provider", () => {
    const changed = vi.fn();
    window.addEventListener(THEME_CHANGE_EVENT, changed);
    applyDeployedPalette(" Dracula ");
    window.removeEventListener(THEME_CHANGE_EVENT, changed);
    expect(document.documentElement.getAttribute("data-palette")).toBe("dracula");
    expect(store.size).toBe(0);
    expect(changed).toHaveBeenCalledTimes(1);
    expect(readEffectiveThemeState().palette).toBe("dracula");
  });

  it("leaves a stored palette choice alone", () => {
    store.set("dt-palette", "aura");
    document.documentElement.setAttribute("data-palette", "aura");
    applyDeployedPalette("dracula");
    expect(document.documentElement.getAttribute("data-palette")).toBe("aura");
    expect(store.get("dt-palette")).toBe("aura");
    expect(readEffectiveThemeState().palette).toBe("aura");
  });

  it("treats an unknown stored palette as no choice", () => {
    store.set("dt-palette", "draculaa");
    applyDeployedPalette("dracula");
    expect(document.documentElement.getAttribute("data-palette")).toBe("dracula");
  });

  it("reads the painted palette when storage throws", () => {
    document.documentElement.setAttribute("data-palette", "dracula");
    vi.stubGlobal("localStorage", {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
      removeItem: () => {
        throw new Error("blocked");
      },
    });
    expect(readEffectiveThemeState().palette).toBe("dracula");
  });

  it("stores only the mode for /theme <mode>, never the painted palette", () => {
    document.documentElement.setAttribute("data-palette", "dracula");
    const writes: string[] = [];
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => {
        writes.push(k);
        store.set(k, String(v));
      },
      removeItem: (k: string) => void store.delete(k),
    });
    applyThemeModeKeepingPalette("light");
    expect(writes).toEqual(["dt-theme"]);
    expect(store.get("dt-theme")).toBe("light");
    expect(document.documentElement.getAttribute("data-palette")).toBe("dracula");
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
  });

  it("has dt-theme stored before the change event fires, so the provider syncs the new mode", () => {
    const seen: Array<string | null> = [];
    const onChange = () => seen.push(store.get("dt-theme") ?? null);
    window.addEventListener(THEME_CHANGE_EVENT, onChange);
    applyThemeModeKeepingPalette("light");
    window.removeEventListener(THEME_CHANGE_EVENT, onChange);
    expect(seen).toEqual(["light"]);
  });

  it("paints the deployment palette when storage access throws (no stored choice)", () => {
    vi.stubGlobal("localStorage", {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
      removeItem: () => {
        throw new Error("blocked");
      },
    });
    applyDeployedPalette("dracula");
    expect(document.documentElement.getAttribute("data-palette")).toBe("dracula");
  });

  it("leaves a pinned embed document alone", () => {
    const meta = document.createElement("meta");
    meta.setAttribute("name", "theme-color");
    meta.setAttribute("content", "#121417");
    document.head.append(meta);
    document.documentElement.setAttribute("data-theme-pin", "1");
    const changed = vi.fn();
    window.addEventListener(THEME_CHANGE_EVENT, changed);
    applyDeployedPalette("dracula");
    window.removeEventListener(THEME_CHANGE_EVENT, changed);
    document.documentElement.removeAttribute("data-theme-pin");
    expect(document.documentElement.hasAttribute("data-palette")).toBe(false);
    expect(meta.getAttribute("content")).toBe("#121417");
    expect(changed).not.toHaveBeenCalled();
    meta.remove();
  });

  it("ignores an unknown or default deployment palette", () => {
    applyDeployedPalette("not-a-palette");
    applyDeployedPalette("default");
    applyDeployedPalette(null);
    expect(document.documentElement.hasAttribute("data-palette")).toBe(false);
  });
});

describe("unified deployment theme policy (pre-paint script + shell parity)", () => {
  let store: Map<string, string>;
  let meta: HTMLMetaElement;

  function stubMedia(prefersLight: boolean) {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("light") ? prefersLight : !prefersLight,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
  }

  function runPrePaint(policy: DeploymentThemePolicy) {
    const script = buildDeploymentThemeScript(policy);
    new Function(script)();
    return {
      mode: document.documentElement.getAttribute("data-theme"),
      palette: document.documentElement.getAttribute("data-palette") ?? "default",
      themeColor: meta.getAttribute("content"),
    };
  }

  beforeEach(() => {
    store = new Map();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, String(v)),
      removeItem: (k: string) => void store.delete(k),
      clear: () => store.clear(),
      key: (i: number) => [...store.keys()][i] ?? null,
      get length() {
        return store.size;
      },
    });
    stubMedia(false);
    document.documentElement.removeAttribute("data-theme");
    document.documentElement.removeAttribute("data-palette");
    document.documentElement.removeAttribute("data-theme-default");
    document.documentElement.removeAttribute("data-theme-pin");
    document.querySelectorAll('meta[name="theme-color"]').forEach((el) => el.remove());
    meta = document.createElement("meta");
    meta.setAttribute("name", "theme-color");
    meta.setAttribute("content", "");
    document.head.append(meta);
  });

  afterEach(() => {
    meta.remove();
    vi.unstubAllGlobals();
  });

  it("ignores an unknown stored dt-palette before paint and in shell, painting the configured palette", () => {
    store.set("dt-palette", "stale-unknown-palette");
    const policy: DeploymentThemePolicy = {
      defaultMode: "light",
      defaultPalette: "datatap",
      allowedThemes: ["datatap-light", "datatap-dark"],
      fixedDefaultMode: true,
    };

    const expected = resolveDeploymentTheme(policy, {
      storedTheme: null,
      storedPalette: "stale-unknown-palette",
      prefersLight: false,
    });
    expect(expected).toEqual({
      mode: "light",
      palette: "datatap",
      themeColor: themeColorFor("datatap", "light"),
    });

    const prePaint = runPrePaint(policy);
    expect(prePaint).toEqual(expected);

    document.documentElement.removeAttribute("data-palette");
    applyDeploymentThemePolicy(policy);
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(document.documentElement.getAttribute("data-palette")).toBe("datatap");
    expect(meta.getAttribute("content")).toBe(themeColorFor("datatap", "light"));
  });

  it("honors a stored 'default' palette when the allowlist includes default, in both pre-paint and shell", () => {
    store.set("dt-palette", "default");
    const policy: DeploymentThemePolicy = {
      defaultMode: "light",
      defaultPalette: "datatap",
      allowedThemes: ["default-light", "default-dark", "datatap-light", "datatap-dark"],
      fixedDefaultMode: true,
    };

    const expected = resolveDeploymentTheme(policy, {
      storedTheme: null,
      storedPalette: "default",
      prefersLight: false,
    });
    expect(expected).toEqual({
      mode: "light",
      palette: "default",
      themeColor: themeColorFor("default", "light"),
    });

    // Simulate pre-existing data-palette attribute being cleared for 'default'
    document.documentElement.setAttribute("data-palette", "datatap");
    const prePaint = runPrePaint(policy);
    expect(prePaint).toEqual(expected);
    expect(document.documentElement.hasAttribute("data-palette")).toBe(false);

    document.documentElement.setAttribute("data-palette", "datatap");
    applyDeploymentThemePolicy(policy);
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(document.documentElement.hasAttribute("data-palette")).toBe(false);
    expect(meta.getAttribute("content")).toBe(themeColorFor("default", "light"));
  });

  it("falls back from stored 'default' to configured palette when allowlist excludes default", () => {
    store.set("dt-palette", "default");
    const policy: DeploymentThemePolicy = {
      defaultMode: "light",
      defaultPalette: "datatap",
      allowedThemes: ["datatap-light", "datatap-dark"],
      fixedDefaultMode: true,
    };

    const expected = resolveDeploymentTheme(policy, {
      storedTheme: null,
      storedPalette: "default",
      prefersLight: false,
    });
    expect(expected).toEqual({
      mode: "light",
      palette: "datatap",
      themeColor: themeColorFor("datatap", "light"),
    });

    const prePaint = runPrePaint(policy);
    expect(prePaint).toEqual(expected);

    document.documentElement.removeAttribute("data-palette");
    applyDeploymentThemePolicy(policy);
    expect(document.documentElement.getAttribute("data-palette")).toBe("datatap");
    expect(meta.getAttribute("content")).toBe(themeColorFor("datatap", "light"));
  });

  it("computes theme-color from the resolved allowed palette, not blindly from the configured default", () => {
    store.set("dt-theme", "dark");
    store.set("dt-palette", "dracula");
    const policy: DeploymentThemePolicy = {
      defaultMode: "light",
      defaultPalette: "datatap",
      allowedThemes: ["datatap-light", "datatap-dark", "dracula-light", "dracula-dark"],
      fixedDefaultMode: true,
    };

    const prePaint = runPrePaint(policy);
    expect(prePaint).toEqual({
      mode: "dark",
      palette: "dracula",
      themeColor: themeColorFor("dracula", "dark"),
    });

    document.documentElement.removeAttribute("data-palette");
    applyDeploymentThemePolicy(policy);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(document.documentElement.getAttribute("data-palette")).toBe("dracula");
    expect(meta.getAttribute("content")).toBe(themeColorFor("dracula", "dark"));
  });

  it("loads light on a dark OS when fixedDefaultMode is set (trial), while explicit stored choice still wins", () => {
    stubMedia(false); // dark OS
    const trialPolicy: DeploymentThemePolicy = {
      defaultMode: "light",
      defaultPalette: "datatap",
      allowedThemes: ["datatap-light", "datatap-dark"],
      fixedDefaultMode: true,
    };

    expect(runPrePaint(trialPolicy)).toEqual({
      mode: "light",
      palette: "datatap",
      themeColor: themeColorFor("datatap", "light"),
    });
    applyDeploymentThemePolicy(trialPolicy);
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(document.documentElement.getAttribute("data-theme-default")).toBe("light");

    // Explicit stored dark choice wins over fixedDefaultMode.
    store.set("dt-theme", "dark");
    expect(runPrePaint(trialPolicy)).toEqual({
      mode: "dark",
      palette: "datatap",
      themeColor: themeColorFor("datatap", "dark"),
    });
    applyDeploymentThemePolicy(trialPolicy);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  });

  it("follows OS on a deployment with an allowlist when fixedDefaultMode is omitted, while explicit stored choice wins", () => {
    const allowlistOnlyPolicy: DeploymentThemePolicy = {
      defaultMode: "light",
      defaultPalette: "datatap",
      allowedThemes: ["datatap-light", "datatap-dark"],
    };

    // Dark OS -> follows OS (dark), does not set data-theme-default.
    stubMedia(false);
    expect(runPrePaint(allowlistOnlyPolicy)).toEqual({
      mode: "dark",
      palette: "datatap",
      themeColor: themeColorFor("datatap", "dark"),
    });
    applyDeploymentThemePolicy(allowlistOnlyPolicy);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(document.documentElement.hasAttribute("data-theme-default")).toBe(false);

    // Light OS -> follows OS (light).
    stubMedia(true);
    expect(runPrePaint(allowlistOnlyPolicy)).toEqual({
      mode: "light",
      palette: "datatap",
      themeColor: themeColorFor("datatap", "light"),
    });
    applyDeploymentThemePolicy(allowlistOnlyPolicy);
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");

    // Explicit stored choice wins over OS.
    stubMedia(false);
    store.set("dt-theme", "light");
    expect(runPrePaint(allowlistOnlyPolicy)).toEqual({
      mode: "light",
      palette: "datatap",
      themeColor: themeColorFor("datatap", "light"),
    });
    applyDeploymentThemePolicy(allowlistOnlyPolicy);
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
  });

  it("creates meta[name=theme-color] when missing under blocked storage in both pre-paint and hydration fast path", () => {
    vi.stubGlobal("localStorage", {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
      removeItem: () => {
        throw new Error("blocked");
      },
    });
    const policy: DeploymentThemePolicy = {
      defaultMode: "light",
      defaultPalette: "datatap",
      allowedThemes: ["datatap-light", "datatap-dark"],
      fixedDefaultMode: true,
    };

    // Pre-paint script with no existing meta[name="theme-color"] element.
    document.querySelectorAll('meta[name="theme-color"]').forEach((el) => el.remove());
    expect(document.querySelector('meta[name="theme-color"]')).toBeNull();
    new Function(buildDeploymentThemeScript(policy))();
    const createdByScript = document.querySelector('meta[name="theme-color"]');
    expect(createdByScript).not.toBeNull();
    expect(createdByScript?.getAttribute("content")).toBe(themeColorFor("datatap", "light"));

    // Hydration fast path (attributes already match resolved mode/palette) with meta missing.
    document.querySelectorAll('meta[name="theme-color"]').forEach((el) => el.remove());
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(document.documentElement.getAttribute("data-palette")).toBe("datatap");
    applyDeploymentThemePolicy(policy);
    const createdByHydration = document.querySelector('meta[name="theme-color"]');
    expect(createdByHydration).not.toBeNull();
    expect(createdByHydration?.getAttribute("content")).toBe(themeColorFor("datatap", "light"));
  });
});
