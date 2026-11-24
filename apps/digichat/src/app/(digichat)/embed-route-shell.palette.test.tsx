/** Tenant palette first paint on the embed shell. */
import { createElement, isValidElement, type ReactElement } from "react";
import { prerender } from "react-dom/static";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetEmbedTenantRegistryForTests } from "@/lib/embed-tenants";
import { resetDigichatConfigForTests } from "@/lib/deploy-config/loader";

let requestHeaders = new Headers();
vi.mock("next/headers", () => ({ headers: async () => requestHeaders }));
vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new Error("NEXT_NOT_FOUND");
  },
  useRouter: () => ({ push() {}, replace() {}, refresh() {}, back() {}, prefetch() {} }),
  usePathname: () => "/embed",
  useSearchParams: () => new URLSearchParams(),
}));

const { default: EmbedRouteShell } = await import("./embed-route-shell");

const HOST = "localhost";
const TOKEN = "local-test-palette-token";

function registry(): string {
  return JSON.stringify({
    [HOST]: {
      slug: "local-test",
      gateMode: "ungated",
      theme: "light",
      skin: "digichat",
      palette: "datatap",
      accent: { color: "#b5562b", foreground: "#fff7f2" },
      attribution: false,
      token: TOKEN,
      backend: {
        type: "foundry",
        projectEndpoint: "https://example.services.ai.azure.com",
        agentName: "agent",
      },
    },
  });
}

function clientProps(node: unknown): Record<string, unknown> {
  const walk = (n: unknown): Record<string, unknown> | null => {
    if (Array.isArray(n)) {
      for (const child of n) {
        const hit = walk(child);
        if (hit) return hit;
      }
      return null;
    }
    if (!isValidElement(n)) return null;
    const el = n as ReactElement<Record<string, unknown>>;
    const props = el.props ?? {};
    if (typeof el.type === "function" && "initialTenantCfg" in props) return props;
    return walk(props.children);
  };
  return walk(node) ?? {};
}

async function renderHtml(params: Record<string, string> = {}) {
  const tree = await EmbedRouteShell({ params: { host: HOST, token: TOKEN, ...params } });
  const { prelude } = await prerender(createElement(() => tree));
  const html = await new Response(prelude).text();
  const props = clientProps(tree);
  return { html, props: props.initialTenantCfg as Record<string, unknown> };
}

beforeEach(() => {
  vi.stubEnv("DIGICHAT_EMBED_TENANTS", registry());
  vi.stubEnv("DIGICHAT_CONFIG_PATH", "");
  requestHeaders = new Headers({ "x-embed-token": TOKEN });
  resetEmbedTenantRegistryForTests();
  resetDigichatConfigForTests();
});

afterEach(() => {
  vi.unstubAllEnvs();
  resetEmbedTenantRegistryForTests();
  resetDigichatConfigForTests();
});

describe("embed tenant palette first paint", () => {
  it("projects palette into the client config and strips redundant accent", async () => {
    const { props } = await renderHtml();
    expect(props.palette).toBe("datatap");
    expect(props.accent).toBeNull();
  });

  it("inlines tenant palette pin and palette-aware digichat canvas CSS", async () => {
    const { html } = await renderHtml();
    expect(html).toContain('"datatap"');
    expect(html).toMatch(/var t="datatap"/);
    expect(html).toContain(":root[data-palette]{--embed-canvas:var(--bg)}");
  });

  it("keeps the UA colour scheme off the root so the host ground shows through", async () => {
    const { html } = await renderHtml();
    // `color-scheme: dark` on html/body makes the UA paint its dark canvas
    // base colour (#121212) behind a transparent root — a rectangle on a black
    // host. The scheme belongs on the shell, where it only themes widgets.
    expect(html).not.toContain("body{color-scheme");
    expect(html).toContain(":root:root{color-scheme:light}");
    expect(html).toContain(".dc-embed-shell{color-scheme:dark}");
    expect(html).toContain(".dc-embed-shell{color-scheme:light}");
  });

  it("keeps ?palette= ahead of the tenant default in the pin script", async () => {
    const { html } = await renderHtml({ palette: "dracula" });
    expect(html).toContain("get('palette')");
    expect(html).toContain('"datatap"');
    expect(html).toMatch(/var t="datatap"/);
  });
});