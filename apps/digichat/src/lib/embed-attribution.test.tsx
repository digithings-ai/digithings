// @vitest-environment happy-dom
/**
 * synthetic-oem surfaces carry no "powered by digichat" or "by digichat" text: the
 * website `/embed` tenant and the `/t/{id}` trial both resolve
 * `attribution: false`, and every credit node the two paths can mount reads
 * that value.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  DEFAULT_SKIN_CHROME,
  SkinChromeProvider,
  SkinCredit,
} from "@digithings-ai/ui/chat/stock";
import { loadDigichatConfig } from "@/lib/deploy-config/loader";
import { toDigichatClientConfig } from "@/lib/deploy-config/client-projection";
import { toEmbedClientConfig } from "@/lib/embed-client-config";
import { parseEmbedTenants } from "@/lib/embed-tenants";
import { resolveAttributionPlacement, shouldRenderEmbedBrandHeader } from "@/lib/embed-ui-flags";
import { resolveRouteClientConfig } from "@/lib/route-client-config";

const read = (path: string) => readFileSync(resolve(__dirname, path), "utf8");

const WEBSITE = parseEmbedTenants(
  JSON.stringify({
    "dev.synthetic-oem.stream": {
      slug: "synthetic-oem-dev",
      token: "website-token",
      skin: "digichat",
      palette: "github",
      theme: "light",
      attribution: false,
      gateMode: "trial_form",
      backend: {
        type: "foundry",
        projectEndpoint: "https://dg-agentic-synthetic-oem.services.ai.azure.com/api/projects/p",
        agentName: "digichat-dev",
      },
    },
  }),
).get("dev.synthetic-oem.stream");

const TRIAL = loadDigichatConfig({
  fileContents: read("../../config/fixtures/synthetic-oem-trial.yaml"),
  env: {},
}).deployment;

/** The credit as a skin mounts it, under the shell's resolved chrome. */
function credit(attribution: boolean, explicit?: boolean) {
  return render(
    <SkinChromeProvider value={{ ...DEFAULT_SKIN_CHROME, attribution }}>
      <SkinCredit {...(explicit === undefined ? {} : { attribution: explicit })} />
    </SkinChromeProvider>,
  ).container;
}

describe("no digichat credit on synthetic-oem surfaces", () => {
  it("resolves attribution off for the website tenant and the trial", () => {
    if (!WEBSITE || !TRIAL) throw new Error("fixture did not parse");
    const embed = toEmbedClientConfig(WEBSITE);
    expect(embed.attribution).toBe(false);
    expect(resolveRouteClientConfig({ mode: "embed", tenant: embed }).chrome.attribution).toBe(
      false,
    );
    expect(toDigichatClientConfig(TRIAL).chrome.attribution).toBe(false);
  });

  it("/embed: the gate and paywall footer slot and the brand header carry no credit", () => {
    if (!WEBSITE) throw new Error("fixture did not parse");
    const embed = toEmbedClientConfig(WEBSITE);
    for (const headerTitle of [null, "synthetic-oem"]) {
      expect(
        resolveAttributionPlacement({ attribution: embed.attribution, headerTitle }),
      ).not.toBe("footer");
    }
    // The header form "(by digichat)" only mounts with the brand header,
    // which the digichat skin never renders.
    expect(shouldRenderEmbedBrandHeader({ skin: embed.skin ?? "", headerTitle: "synthetic-oem" })).toBe(
      false,
    );
    // The footer slot is the gate branch's only credit, and it is gated.
    const code = read("../app/(digichat)/embed/embed-client.tsx");
    expect(code).toMatch(
      /const footerSlot = footerAttribution \? \(\s*<SkinCredit attribution=\{footerAttribution\} \/>\s*\) : null;/,
    );
    expect(code.match(/<SkinCredit\b/g)).toHaveLength(1);
    expect(credit(true, false).querySelector('[data-slot="aui_credit"]')).toBeNull();
  });

  it("/embed and /t: the skin's own credit reads the shell's attribution", () => {
    const off = credit(false);
    expect(off.querySelector('[data-slot="aui_credit"]')).toBeNull();
    expect(off.textContent ?? "").not.toMatch(/digichat/i);
    // The control: the same mount with attribution on does render it.
    expect(credit(true).querySelector('[data-slot="aui_credit"]')?.textContent).toMatch(
      /powered by digichat/,
    );
    // Both routes paint through ProductStockShell, which hands the resolved
    // chrome value to that context.
    expect(read("../components/stock/product-shell.tsx")).toMatch(
      /attribution:\s*cfg\.chrome\.attribution,/,
    );
  });
});

describe("one image, the config decides the credit", () => {
  /** A minimal single-deployment document whose only chrome key is given. */
  const load = (chrome: string) =>
    loadDigichatConfig({
      fileContents:
        "version: 1\ndeployment:\n  slug: acme\n  backend:\n    type: digigraph\n" +
        `  chrome: ${chrome}\n`,
      env: {},
    }).deployment;

  it("renders the footer when the document omits attribution", () => {
    const dep = load("{}");
    expect(toDigichatClientConfig(dep).chrome.attribution).toBe(true);
    const resolved = toDigichatClientConfig(dep).chrome.attribution;
    expect(credit(resolved).querySelector('[data-slot="aui_credit"]')?.textContent).toMatch(
      /powered by digichat/,
    );
  });

  it("renders no footer when the document sets attribution false", () => {
    const dep = load('{ "attribution": false }');
    expect(toDigichatClientConfig(dep).chrome.attribution).toBe(false);
    const resolved = toDigichatClientConfig(dep).chrome.attribution;
    const dom = credit(resolved);
    expect(dom.querySelector('[data-slot="aui_credit"]')).toBeNull();
    expect(dom.textContent ?? "").not.toMatch(/digichat/i);
  });
});
