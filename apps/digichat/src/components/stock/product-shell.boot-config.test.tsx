// @vitest-environment happy-dom
"use client";

/**
 * The boot cover follows `chrome.loading` on both the product path and the
 * verified `/embed` path. A white-label OEM tenant's trial and website embed
 * must never mount the DIGICHAT hero banner, and a configured `none` is not
 * reversible by the `?boot=` lab knob.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, render } from "@testing-library/react";
import type { AssistantRuntime } from "@assistant-ui/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/warmup-gate", () => ({
  startWarmup: () => new Promise<boolean>(() => {}),
  getWarmupServiceNames: () => ["auth", "assistant"],
}));
vi.mock("@digithings-ai/ui/chat/stock/thread", () => ({
  Thread: () => <div data-testid="stock-thread" />,
}));
vi.mock("@digithings-ai/ui/chat/skins", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@digithings-ai/ui/chat/skins")>();
  return { ...actual, ThreadSkinView: () => <div data-testid="stock-thread" /> };
});
vi.mock("@assistant-ui/react", async () => {
  const actual = await vi.importActual<typeof import("@assistant-ui/react")>("@assistant-ui/react");
  const state = { thread: { messages: [] as unknown[] } };
  return {
    ...actual,
    AssistantRuntimeProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
    RuntimeAdapterProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
    AuiConfig: (c: unknown) => c,
    Suggestions: (s: unknown) => s,
    useAuiState: <T,>(selector: (s: typeof state) => T) => selector(state),
  };
});

import { ProductStockShell } from "./product-shell";
import { loadDigichatConfig } from "@/lib/deploy-config/loader";
import { resolveRouteClientConfig } from "@/lib/route-client-config";
import { toEmbedClientConfig, type EmbedTenantClientConfig } from "@/lib/embed-client-config";
import { parseEmbedTenants } from "@/lib/embed-tenants";

const TRIAL_YAML = readFileSync(resolve(__dirname, "../../../config/fixtures/synthetic-oem-trial.yaml"), "utf8");

/** The OEM website tenant as ops configure it: a record, loading opted out. */
function oemEmbed(extra: Record<string, unknown> = {}): EmbedTenantClientConfig {
  const tenant = parseEmbedTenants(
    JSON.stringify({
      "dev.synthetic-oem.stream": {
        slug: "synthetic-oem-dev",
        token: "website-token",
        skin: "digichat",
        palette: "github",
        title: "synthetic-oem Chat",
        attribution: false,
        gateMode: "trial_form",
        backend: { type: "digigraph" },
        ...extra,
      },
    }),
  ).get("dev.synthetic-oem.stream");
  if (!tenant) throw new Error("fixture tenant missing");
  return toEmbedClientConfig(tenant);
}

function mount(clientConfig: ReturnType<typeof resolveRouteClientConfig>, bootLabVariant?: string) {
  vi.useFakeTimers();
  try {
    const view = render(
      <ProductStockShell
        runtime={{} as AssistantRuntime}
        clientConfig={clientConfig}
        {...(bootLabVariant ? { bootLabVariant } : {})}
      />,
    );
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    return view.container;
  } finally {
    vi.useRealTimers();
  }
}

const bannerMarkup = (c: HTMLElement) =>
  c.querySelector('[data-variant="banner"]') !== null || c.querySelector('[aria-label="digichat"]') !== null;

describe("boot cover on the product path", () => {
  it("synthetic-oem trial config mounts the synthetic-oem brand cover, no DIGICHAT banner", () => {
    const deployment = loadDigichatConfig({ fileContents: TRIAL_YAML, env: {} }).deployment;
    const container = mount(resolveRouteClientConfig({ mode: "product", deployment }));
    expect(container.querySelector('[data-variant="brand"]')).toBeTruthy();
    expect(bannerMarkup(container)).toBe(false);
    expect(container.textContent).toContain("synthetic-oem Chat");
  });

  it("the trial config with loading none mounts no boot cover at all", () => {
    const deployment = loadDigichatConfig({
      fileContents: TRIAL_YAML.replace("loading: brand", "loading: none"),
      env: {},
    }).deployment;
    const container = mount(resolveRouteClientConfig({ mode: "product", deployment }));
    expect(container.querySelector("[data-variant]")).toBeNull();
  });
});

describe("boot cover on /embed", () => {
  it("a synthetic-oem embed record with loading none mounts no boot cover", () => {
    const client = resolveRouteClientConfig({ mode: "embed", tenant: oemEmbed({ loading: "none" }) });
    const container = mount(client);
    expect(container.querySelector("[data-variant]")).toBeNull();
    expect(bannerMarkup(container)).toBe(false);
  });

  it("a synthetic-oem embed record with loading brand mounts the brand cover, not the banner", () => {
    const client = resolveRouteClientConfig({ mode: "embed", tenant: oemEmbed({ loading: "brand" }) });
    const container = mount(client);
    expect(container.querySelector('[data-variant="brand"]')).toBeTruthy();
    expect(bannerMarkup(container)).toBe(false);
  });

  it("an embed record that omits loading keeps the default banner", () => {
    const client = resolveRouteClientConfig({ mode: "embed", tenant: oemEmbed() });
    expect(mount(client).querySelector('[data-variant="banner"]')).toBeTruthy();
  });

  it("a configured none is not reversed by the ?boot= lab variant", () => {
    const client = resolveRouteClientConfig({ mode: "embed", tenant: oemEmbed({ loading: "none" }) });
    expect(mount(client, "banner").querySelector("[data-variant]")).toBeNull();
  });
});
