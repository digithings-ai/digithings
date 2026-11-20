import { describe, it, expect, afterEach, vi } from "vitest";
import {
  THEME_MESSAGE_TYPE,
  MAX_THEME_AGE_MS,
  parseEmbedPaletteParam,
  parseEmbedThemeParam,
  buildThemeMessage,
  parseThemeMessage,
  applyEmbedDocumentTheme,
  applyEmbedPalette,
  embedThemeColor,
  embedThemePick,
  embedThemePrefs,
  embedUserThemeKey,
  resolveEmbedPalette,
  resolveEmbedTheme,
  readEmbedUserTheme,
  writeEmbedUserTheme,
} from "./embed-theme-messages";

describe("embed-theme-messages", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("exports digichat:theme", () => {
    expect(THEME_MESSAGE_TYPE).toBe("digichat:theme");
    expect(buildThemeMessage("light").type).toBe("digichat:theme");
  });

  describe("parseEmbedThemeParam", () => {
    it("accepts light and dark only", () => {
      expect(parseEmbedThemeParam("light")).toBe("light");
      expect(parseEmbedThemeParam("dark")).toBe("dark");
      expect(parseEmbedThemeParam("midnight")).toBeNull();
      expect(parseEmbedThemeParam(undefined)).toBeNull();
      expect(parseEmbedThemeParam(null)).toBeNull();
      expect(parseEmbedThemeParam("")).toBeNull();
    });
  });

  describe("parseThemeMessage", () => {
    const allowed = new Set(["https://digithings.ai"]);

    it("accepts a well-formed theme from digithings.ai", () => {
      const event = {
        origin: "https://digithings.ai",
        data: buildThemeMessage("light"),
      } as MessageEvent;
      expect(parseThemeMessage(event, allowed)?.theme).toBe("light");
    });

    it("ignores wrong origin", () => {
      const event = {
        origin: "https://evil.example",
        data: buildThemeMessage("dark"),
      } as MessageEvent;
      expect(parseThemeMessage(event, allowed)).toBeNull();
    });

    it("rejects invalid theme values", () => {
      const event = {
        origin: "https://digithings.ai",
        data: { type: THEME_MESSAGE_TYPE, theme: "auto", ts: Date.now() },
      } as MessageEvent;
      expect(parseThemeMessage(event, allowed)).toBeNull();
    });

    it("rejects missing or stale ts", () => {
      const noTs = {
        origin: "https://digithings.ai",
        data: { type: THEME_MESSAGE_TYPE, theme: "light" },
      } as MessageEvent;
      expect(parseThemeMessage(noTs, allowed)).toBeNull();

      vi.useFakeTimers();
      vi.setSystemTime(new Date("2026-08-10T12:00:00Z"));
      const stale = {
        origin: "https://digithings.ai",
        data: buildThemeMessage("dark", Date.now() - MAX_THEME_AGE_MS - 1),
      } as MessageEvent;
      expect(parseThemeMessage(stale, allowed)).toBeNull();
    });

    it("carries a known palette and drops an unknown or default one", () => {
      const event = {
        origin: "https://digithings.ai",
        data: buildThemeMessage("dark", Date.now(), "dracula"),
      } as MessageEvent;
      expect(parseThemeMessage(event, allowed)?.palette).toBe("dracula");

      const unknown = {
        origin: "https://digithings.ai",
        data: { ...buildThemeMessage("dark"), palette: "nope" },
      } as MessageEvent;
      const parsed = parseThemeMessage(unknown, allowed);
      // An unknown palette costs the palette, never the theme.
      expect(parsed?.theme).toBe("dark");
      expect(parsed && "palette" in parsed).toBe(false);

      const fallback = {
        origin: "https://digithings.ai",
        data: { ...buildThemeMessage("dark"), palette: "default" },
      } as MessageEvent;
      const fallbackParsed = parseThemeMessage(fallback, allowed);
      expect(fallbackParsed?.theme).toBe("dark");
      expect(fallbackParsed && "palette" in fallbackParsed).toBe(false);
    });
  });

  describe("applyEmbedDocumentTheme", () => {
    it("sets data-theme and mirrors .light/.dark classes", () => {
      const classes = new Set<string>();
      let dataTheme = "";
      const el = {
        setAttribute(name: string, value: string) {
          if (name === "data-theme") dataTheme = value;
        },
        classList: {
          add(...tokens: string[]) {
            for (const t of tokens) classes.add(t);
          },
          remove(...tokens: string[]) {
            for (const t of tokens) classes.delete(t);
          },
        },
      };

      applyEmbedDocumentTheme("light", el);
      expect(dataTheme).toBe("light");
      expect(classes.has("light")).toBe(true);
      expect(classes.has("dark")).toBe(false);

      applyEmbedDocumentTheme("dark", el);
      expect(dataTheme).toBe("dark");
      expect(classes.has("dark")).toBe(true);
      expect(classes.has("light")).toBe(false);
    });
  });
});

describe("embed /theme pick (2.6.6)", () => {
  function memoryStore() {
    const map = new Map<string, string>();
    return {
      map,
      getItem: (k: string) => map.get(k) ?? null,
      setItem: (k: string, v: string) => void map.set(k, v),
      removeItem: (k: string) => void map.delete(k),
    };
  }

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("keys the pick by tenant slug so tenants on one origin never share it", () => {
    expect(embedUserThemeKey("tenantb")).toBe("dc-embed-theme:tenantb");
    const store = memoryStore();
    writeEmbedUserTheme(embedUserThemeKey("a"), { mode: "light", palette: "aura" }, store);
    expect(readEmbedUserTheme(embedUserThemeKey("a"), store)).toEqual({
      mode: "light",
      palette: "aura",
    });
    expect(readEmbedUserTheme(embedUserThemeKey("b"), store)).toBeNull();
  });

  it("writes the pick to sessionStorage, never to localStorage", () => {
    const session = memoryStore();
    const local = memoryStore();
    vi.stubGlobal("sessionStorage", session);
    vi.stubGlobal("localStorage", local);
    const key = embedUserThemeKey("a");
    writeEmbedUserTheme(key, { mode: "light", palette: "aura" });
    expect(session.map.get(key)).toBe(JSON.stringify({ mode: "light", palette: "aura" }));
    expect(local.map.size).toBe(0);
    expect(readEmbedUserTheme(key)).toEqual({ mode: "light", palette: "aura" });
  });

  it("keeps the pick in memory when sessionStorage is blocked", () => {
    vi.stubGlobal("sessionStorage", {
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
    const key = embedUserThemeKey("blocked");
    writeEmbedUserTheme(key, { mode: "dark", palette: "dracula" });
    expect(readEmbedUserTheme(key)).toEqual({ mode: "dark", palette: "dracula" });
    writeEmbedUserTheme(key, null);
    expect(readEmbedUserTheme(key)).toBeNull();
  });

  it("keeps the pick in memory when sessionStorage reads work but writes throw", () => {
    const reads = memoryStore();
    vi.stubGlobal("sessionStorage", {
      getItem: reads.getItem,
      setItem: () => {
        throw new Error("QuotaExceededError");
      },
      removeItem: reads.removeItem,
    });
    const key = embedUserThemeKey("quota");
    writeEmbedUserTheme(key, { mode: "light", palette: "aura" });
    expect(readEmbedUserTheme(key)).toEqual({ mode: "light", palette: "aura" });
  });

  it("falls back to memory when a write fails after the probe passed", () => {
    const backing = memoryStore();
    let failWrites = false;
    vi.stubGlobal("sessionStorage", {
      getItem: backing.getItem,
      setItem: (k: string, v: string) => {
        if (failWrites && !k.endsWith("-probe")) throw new Error("QuotaExceededError");
        backing.setItem(k, v);
      },
      removeItem: backing.removeItem,
    });
    const key = embedUserThemeKey("late-quota");
    expect(readEmbedUserTheme(key)).toBeNull();
    failWrites = true;
    writeEmbedUserTheme(key, { mode: "dark", palette: "dracula" });
    expect(readEmbedUserTheme(key)).toEqual({ mode: "dark", palette: "dracula" });
  });

  it("a tenant slugged probe keeps its pick: the probe key is not a pick key", () => {
    const backing = memoryStore();
    vi.stubGlobal("sessionStorage", backing);
    const key = embedUserThemeKey("probe");
    backing.setItem(key, JSON.stringify({ mode: "light", palette: "aura" }));
    expect(readEmbedUserTheme(key)).toEqual({ mode: "light", palette: "aura" });
    expect(readEmbedUserTheme(key)).toEqual({ mode: "light", palette: "aura" });
    expect(backing.getItem(key)).not.toBeNull();
  });

  it("clears the pick, and ignores a malformed one", () => {
    const store = memoryStore();
    const key = embedUserThemeKey("a");
    writeEmbedUserTheme(key, { mode: "dark", palette: "default" }, store);
    writeEmbedUserTheme(key, null, store);
    expect(store.map.size).toBe(0);
    store.setItem(key, "{not json");
    expect(readEmbedUserTheme(key, store)).toBeNull();
    store.setItem(key, JSON.stringify({ mode: "sepia", palette: "aura" }));
    expect(readEmbedUserTheme(key, store)).toBeNull();
    store.setItem(key, JSON.stringify({ mode: "dark", palette: "nope" }));
    expect(readEmbedUserTheme(key, store)).toEqual({ mode: "dark", palette: "default" });
  });

  it("maps /theme auto to no pick, and a mode to a pick that keeps the palette", () => {
    expect(embedThemePick("auto", "aura")).toBeNull();
    expect(embedThemePick("light", "aura")).toEqual({ mode: "light", palette: "aura" });
  });

  it("paints pick > parent > ?theme= > tenant, default dark", () => {
    const pick = { mode: "light" as const, palette: "default" as const };
    expect(resolveEmbedTheme({ pick, parent: "dark", url: "dark", tenant: "dark" })).toBe("light");
    expect(resolveEmbedTheme({ pick: null, parent: "light", url: "dark", tenant: "dark" })).toBe(
      "light",
    );
    expect(resolveEmbedTheme({ pick: null, parent: null, url: "light", tenant: "dark" })).toBe(
      "light",
    );
    expect(resolveEmbedTheme({ pick: null, parent: null, url: null, tenant: "light" })).toBe(
      "light",
    );
    expect(resolveEmbedTheme({ pick: null, parent: null, url: null, tenant: undefined })).toBe(
      "dark",
    );
    // A top-level site document beats the tenant default. A pin (no site) does not.
    expect(
      resolveEmbedTheme({
        pick: null,
        parent: null,
        url: null,
        tenant: "light",
        site: "dark",
      }),
    ).toBe("dark");
    expect(
      resolveEmbedTheme({
        pick: null,
        parent: null,
        url: "light",
        tenant: "dark",
        site: "dark",
      }),
    ).toBe("light");
    // Dropping the pick (/theme auto) returns to the tenant theme.
    expect(
      resolveEmbedTheme({
        pick: embedThemePick("auto", "aura"),
        parent: null,
        url: null,
        tenant: "light",
      }),
    ).toBe("light");
  });

  it("reads ?palette= only when it is the default or a registry id", () => {
    expect(parseEmbedPaletteParam(null)).toBeNull();
    expect(parseEmbedPaletteParam("")).toBeNull();
    expect(parseEmbedPaletteParam("nope")).toBeNull();
    expect(parseEmbedPaletteParam("default")).toBe("default");
    expect(parseEmbedPaletteParam("Dracula")).toBe("dracula");
  });

  it("resolves the one palette channel: pick > parent > default", () => {
    const pick = { mode: "dark" as const, palette: "aura" as const };
    expect(resolveEmbedPalette({ pick, parent: "nord" })).toBe("aura");
    expect(resolveEmbedPalette({ pick: null, parent: "nord" })).toBe("nord");
    expect(resolveEmbedPalette({ pick: null, parent: null })).toBe("default");
    // A default-palette pick still beats the parent, so /theme "default" works.
    expect(
      resolveEmbedPalette({ pick: { mode: "dark", palette: "default" }, parent: "nord" }),
    ).toBe("default");
    // No parent message yet: the URL, then the site document, can still paint.
    expect(
      resolveEmbedPalette({ pick: null, parent: null, url: "dracula", site: "nord" }),
    ).toBe("dracula");
    expect(
      resolveEmbedPalette({ pick: null, parent: null, url: null, tenant: "datatap", site: "nord" }),
    ).toBe("datatap");
    expect(
      resolveEmbedPalette({
        pick: null,
        parent: null,
        url: "dracula",
        tenant: "datatap",
        site: "nord",
      }),
    ).toBe("dracula");
    expect(resolveEmbedPalette({ pick: null, parent: null, site: "nord" })).toBe("nord");
    // Parent theme-only sync keeps URL/tenant palette; parent palette still wins.
    expect(
      resolveEmbedPalette({
        pick: null,
        parent: null,
        parentSeen: true,
        url: "dracula",
        site: "nord",
      }),
    ).toBe("dracula");
    expect(
      resolveEmbedPalette({
        pick: null,
        parent: null,
        parentSeen: true,
        url: null,
        tenant: "datatap",
        site: "nord",
      }),
    ).toBe("datatap");
  });

  it("keeps tenant palette after parent theme-only sync (hydration parity)", () => {
    const palette = resolveEmbedPalette({
      pick: null,
      parent: null,
      parentSeen: true,
      url: null,
      tenant: "datatap",
    });
    expect(palette).toBe("datatap");
    const attrs = new Map<string, string>();
    const doc = {
      documentElement: {
        setAttribute: (k: string, v: string) => void attrs.set(k, v),
        removeAttribute: (k: string) => void attrs.delete(k),
        getAttribute: (k: string) => attrs.get(k) ?? null,
      },
      querySelector: () => null,
    } as unknown as Document;
    applyEmbedPalette(palette, "light", doc);
    expect(attrs.get("data-palette")).toBe("datatap");
  });

  it("paints the palette and keeps theme-color in step", () => {
    const attrs = new Map<string, string>();
    const meta = new Map<string, string>();
    const doc = {
      documentElement: {
        setAttribute: (k: string, v: string) => void attrs.set(k, v),
        removeAttribute: (k: string) => void attrs.delete(k),
      },
      querySelector: (sel: string) =>
        sel === 'meta[name="theme-color"]'
          ? { setAttribute: (k: string, v: string) => void meta.set(k, v) }
          : null,
    } as unknown as Document;
    applyEmbedPalette("aura", "light", doc);
    expect(attrs.get("data-palette")).toBe("aura");
    expect(meta.get("content")).toBe(embedThemeColor("light", "aura"));
    expect(meta.get("content")).not.toBe("#f1f0eb");
    applyEmbedPalette("default", "dark", doc);
    expect(attrs.has("data-palette")).toBe(false);
    expect(meta.get("content")).toBe("#121417");
  });
});

describe("embed /theme hover preview", () => {
  it("previews a pick through onThemePreview without touching the stored pick", () => {
    const onThemePick = vi.fn();
    const onThemePreview = vi.fn();
    const session = new Map<string, string>();
    vi.stubGlobal("sessionStorage", {
      getItem: (k: string) => session.get(k) ?? null,
      setItem: (k: string, v: string) => void session.set(k, v),
      removeItem: (k: string) => void session.delete(k),
    });
    const api = embedThemePrefs({
      theme: { mode: "light", palette: "default" },
      onThemePick,
      onThemePreview,
      openTheme: () => {},
    });
    api.previewTheme!({ preference: "dark", palette: "aura" });
    expect(onThemePreview).toHaveBeenLastCalledWith({ pick: { mode: "dark", palette: "aura" } });
    // "auto" previews dropping the pick; null ends the preview.
    api.previewTheme!({ preference: "auto", palette: "default" });
    expect(onThemePreview).toHaveBeenLastCalledWith({ pick: null });
    api.previewTheme!(null);
    expect(onThemePreview).toHaveBeenLastCalledWith(null);
    expect(onThemePick).not.toHaveBeenCalled();
    expect(session.size).toBe(0);
    vi.unstubAllGlobals();
  });

  it("offers no preview when the host gives no preview hook", () => {
    const api = embedThemePrefs({
      theme: { mode: "light", palette: "default" },
      onThemePick: vi.fn(),
      openTheme: () => {},
    });
    expect(api.previewTheme).toBeUndefined();
  });
});

