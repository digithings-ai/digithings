import { describe, expect, it } from "vitest";
import { toDigichatClientConfig } from "@/lib/deploy-config/client-projection";
import { embedTenantToDeployment, deploymentToEmbedTenant } from "@/lib/deploy-config/loader";
import { ChromeSchema } from "@/lib/deploy-config/schema";
import { bootAssetSrc } from "@/lib/boot-asset";
import { parseEmbedTenants } from "@/lib/embed-tenants";

const ASSET = "https://assets.example.test/graphics/boot.svg";
const MARK = "https://assets.example.test/graphics/mark.svg";

describe("generic loading asset config", () => {
  it("accepts an optional HTTPS SVG URL and keeps the built-in loader when absent", () => {
    expect(ChromeSchema.parse({ loadingAssetUrl: ASSET }).loadingAssetUrl).toBe(ASSET);
    expect(ChromeSchema.parse({ mode: "embed", theme: "dark" }).loadingAssetUrl).toBeUndefined();
  });

  it("rejects non-HTTPS, non-SVG and script-scheme asset URLs", () => {
    for (const bad of [
      "http://assets.example.test/boot.svg",
      "https://assets.example.test/boot.png",
      "javascript:alert(1)",
      "/icons/boot.svg",
      "not a url",
    ]) {
      expect(() => ChromeSchema.parse({ loadingAssetUrl: bad }), bad).toThrow(/loadingAssetUrl/);
    }
  });

  it("accepts HTTPS or legacy local mark URLs and falls back when dark is absent", () => {
    expect(ChromeSchema.parse({ markLight: MARK, markDark: MARK }).markDark).toBe(MARK);
    expect(ChromeSchema.parse({ markLight: "/icons/generic.svg" }).markLight).toBe(
      "/icons/generic.svg",
    );
    expect(() => ChromeSchema.parse({ markDark: "http://assets.example.test/m.svg" })).toThrow(
      /markDark/,
    );
  });

  it("carries the asset and marks through tenant, deployment and browser projection", () => {
    const tenant = parseEmbedTenants(
      JSON.stringify({
        "example.test": {
          slug: "example",
          token: "synthetic-token",
          backend: { type: "digigraph" },
          gateMode: "ungated",
          loadingAssetUrl: ASSET,
          markLight: MARK,
        },
      }),
    ).get("example.test")!;
    const dep = embedTenantToDeployment(tenant);
    expect(dep.chrome.loadingAssetUrl).toBe(ASSET);
    expect(dep.chrome.markLight).toBe(MARK);
    expect(deploymentToEmbedTenant(dep).loadingAssetUrl).toBe(ASSET);
    const client = toDigichatClientConfig(dep).chrome;
    expect(client.loadingAssetUrl).toBe(ASSET);
    expect(client.markLight).toBe(MARK);
  });

  it("selects the theme fragment on the URL and drops a stale one", () => {
    expect(bootAssetSrc(ASSET, "light")).toBe(`${ASSET}#light`);
    expect(bootAssetSrc(ASSET, "dark")).toBe(`${ASSET}#dark`);
    expect(bootAssetSrc(`${ASSET}#dark`, "light")).toBe(`${ASSET}#light`);
  });
});
