// @vitest-environment happy-dom
"use client";

import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AssistantRuntime } from "@assistant-ui/react";
import { ThemeProvider } from "@digithings-ai/ui";
import { themeColorFor } from "@digithings-ai/ui/theme";
import { DEFAULT_CLIENT_CONFIG } from "@/lib/deploy-config";

vi.mock("@/lib/warmup-gate", () => ({
  startWarmup: () => {
    if (typeof document !== "undefined") {
      document.documentElement.dataset.digichatWarmup = "ready";
    }
    return Promise.resolve(true);
  },
  getWarmupServiceNames: () => ["auth", "assistant"],
}));

vi.mock("@digithings-ai/ui/chat/stock/thread", () => ({
  Thread: () => <div data-testid="stock-thread">stock thread</div>,
}));

vi.mock("@digithings-ai/ui/chat/skins", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@digithings-ai/ui/chat/skins")>();
  return {
    ...actual,
    ThreadSkinView: () => <div data-testid="stock-thread">stock thread</div>,
  };
});

vi.mock("@assistant-ui/react", async () => {
  const actual = await vi.importActual<typeof import("@assistant-ui/react")>("@assistant-ui/react");
  const emptyAuiState = { thread: { messages: [] as unknown[] } };
  return {
    ...actual,
    AssistantRuntimeProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
    RuntimeAdapterProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
    AuiConfig: (c: unknown) => c,
    Suggestions: (s: unknown) => s,
    useAuiState: <T,>(selector: (s: typeof emptyAuiState) => T) => selector(emptyAuiState),
  };
});

import { ProductStockShell } from "./product-shell";

type MediaStub = {
  matches: boolean;
  dispatch: (light: boolean) => void;
};

function installMedia(light: boolean): MediaStub {
  const listeners = new Set<(event: { matches: boolean }) => void>();
  const mq = {
    matches: light,
    media: "(prefers-color-scheme: light)",
    addEventListener: (_type: string, fn: (event: { matches: boolean }) => void) => {
      listeners.add(fn);
    },
    removeEventListener: (_type: string, fn: (event: { matches: boolean }) => void) => {
      listeners.delete(fn);
    },
    dispatch(next: boolean) {
      mq.matches = next;
      for (const fn of listeners) fn({ matches: next });
    },
  };
  window.matchMedia = () => mq as unknown as MediaQueryList;
  return mq;
}

describe("ProductStockShell deployment theme policy under external events", () => {
  let store: Map<string, string>;
  let media: MediaStub;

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
    document.documentElement.removeAttribute("data-theme");
    document.documentElement.removeAttribute("data-palette");
    document.documentElement.removeAttribute("data-theme-default");
    document.documentElement.removeAttribute("data-theme-pin");
    document.querySelectorAll('meta[name="theme-color"]').forEach((el) => el.remove());
    media = installMedia(true);
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("enforces the trial allowlist when another tab writes an excluded palette via storage event", () => {
    const runtime = {} as AssistantRuntime;
    render(
      <ThemeProvider>
        <ProductStockShell
          runtime={runtime}
          clientConfig={{
            ...DEFAULT_CLIENT_CONFIG,
            chrome: {
              ...DEFAULT_CLIENT_CONFIG.chrome,
              theme: "light",
              palette: "datatap",
              themes: ["datatap-light", "datatap-dark"],
              fixedDefaultMode: true,
            },
          }}
        />
      </ThemeProvider>,
    );

    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(document.documentElement.getAttribute("data-palette")).toBe("datatap");

    // Another tab writes an excluded palette.
    store.set("dt-palette", "dracula");
    act(() => {
      window.dispatchEvent(new StorageEvent("storage", { key: "dt-palette" }));
    });
    expect(document.documentElement.getAttribute("data-palette")).toBe("datatap");
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(
      document.querySelector('meta[name="theme-color"]')?.getAttribute("content"),
    ).toBe(themeColorFor("datatap", "light"));

    // Another tab writes an allowed mode alongside an excluded palette.
    store.set("dt-theme", "dark");
    store.set("dt-palette", "dracula");
    act(() => {
      window.dispatchEvent(new StorageEvent("storage", { key: "dt-theme" }));
    });
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(document.documentElement.getAttribute("data-palette")).toBe("datatap");
    expect(
      document.querySelector('meta[name="theme-color"]')?.getAttribute("content"),
    ).toBe(themeColorFor("datatap", "dark"));
  });

  it("enforces a light-only allowlist when the OS flips to dark on a non-fixed deployment", () => {
    const runtime = {} as AssistantRuntime;
    media = installMedia(true);
    render(
      <ThemeProvider>
        <ProductStockShell
          runtime={runtime}
          clientConfig={{
            ...DEFAULT_CLIENT_CONFIG,
            chrome: {
              ...DEFAULT_CLIENT_CONFIG.chrome,
              theme: "light",
              palette: "datatap",
              themes: ["datatap-light"],
              fixedDefaultMode: false,
            },
          }}
        />
      </ThemeProvider>,
    );

    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(document.documentElement.getAttribute("data-palette")).toBe("datatap");
    expect(document.documentElement.hasAttribute("data-theme-default")).toBe(false);

    // OS switches to dark: must remain light because dark is not in allowedThemes.
    act(() => {
      media.dispatch(false);
    });
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(document.documentElement.getAttribute("data-palette")).toBe("datatap");
    expect(
      document.querySelector('meta[name="theme-color"]')?.getAttribute("content"),
    ).toBe(themeColorFor("datatap", "light"));
  });

  it("follows OS dark mode when a non-fixed allowlist includes dark", () => {
    const runtime = {} as AssistantRuntime;
    media = installMedia(true);
    render(
      <ThemeProvider>
        <ProductStockShell
          runtime={runtime}
          clientConfig={{
            ...DEFAULT_CLIENT_CONFIG,
            chrome: {
              ...DEFAULT_CLIENT_CONFIG.chrome,
              theme: "light",
              palette: "datatap",
              themes: ["datatap-light", "datatap-dark"],
              fixedDefaultMode: false,
            },
          }}
        />
      </ThemeProvider>,
    );

    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    act(() => {
      media.dispatch(false);
    });
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(document.documentElement.getAttribute("data-palette")).toBe("datatap");
    expect(
      document.querySelector('meta[name="theme-color"]')?.getAttribute("content"),
    ).toBe(themeColorFor("datatap", "dark"));
  });
});
