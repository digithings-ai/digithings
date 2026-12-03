/**
 * Config-only branding on the verified embed path.
 *
 * `chrome.attribution` and `chrome.loading` are deployment config. A host can be
 * described by a YAML entry, by a `DIGICHAT_EMBED_TENANTS` record, or both
 * (the loader merges them), and the verified `/embed` resolution must keep the
 * explicit opt-outs from either side.
 *
 * Attribution precedence for a host present in both sources:
 *   - omitted on both sides            -> on (the default)
 *   - YAML `true`                      -> on, even when the record says false
 *   - record `false`, YAML omitted     -> off
 *   - YAML `false`                     -> off
 * Loading: an explicit record `loading` wins; otherwise the YAML value; the
 * default is `banner`.
 */
import { afterEach, describe, expect, it } from "vitest";
import {
  loadDigichatConfig,
  resetDigichatConfigForTests,
  setDigichatConfigForTests,
} from "@/lib/deploy-config/loader";
import { resolveEmbedClientConfigForPaint } from "@/lib/embed-chat-tenant";
import { parseEmbedTenants } from "@/lib/embed-tenants";
import { resolveRouteClientConfig } from "@/lib/route-client-config";

const HOST = "branding-fixture.example";
const TOKEN = "fixture-not-a-secret";

const record = (extra: Record<string, unknown> = {}) =>
  JSON.stringify({
    [HOST]: {
      slug: "branding-fixture",
      backend: { type: "digigraph" },
      gateMode: "ungated",
      token: TOKEN,
      ...extra,
    },
  });

const yamlHost = (chrome: string) =>
  `version: 1\nhosts:\n  ${HOST}:\n    slug: branding-fixture\n    backend: { type: digigraph }\n    token: ${TOKEN}\n    chrome: ${chrome}\n`;

function embed(fileContents: string | null, tenants?: string) {
  setDigichatConfigForTests(
    loadDigichatConfig({ fileContents, env: { DIGICHAT_EMBED_TENANTS: tenants } }),
  );
  const tenant = resolveEmbedClientConfigForPaint(TOKEN, HOST);
  expect(tenant.slug).toBe("branding-fixture");
  return { tenant, client: resolveRouteClientConfig({ mode: "embed", tenant }) };
}

afterEach(resetDigichatConfigForTests);

describe("embed attribution through the YAML + record host merge", () => {
  it("is on when both sides omit it", () => {
    expect(embed(yamlHost("{}"), record()).tenant.attribution).toBe(true);
  });
  it("is on for a registry-only record that omits it", () => {
    expect(embed(null, record()).tenant.attribution).toBe(true);
  });
  it("is off for a registry-only record that sets false", () => {
    expect(embed(null, record({ attribution: false })).tenant.attribution).toBe(false);
  });
  it("keeps an explicit record false when the matching YAML host omits it", () => {
    expect(embed(yamlHost("{}"), record({ attribution: false })).tenant.attribution).toBe(false);
  });
  it("keeps an explicit YAML false when the record omits it", () => {
    expect(embed(yamlHost("{attribution: false}"), record()).tenant.attribution).toBe(false);
  });
  it("lets an explicit YAML true win over a record false", () => {
    expect(embed(yamlHost("{attribution: true}"), record({ attribution: false })).tenant.attribution).toBe(true);
  });
});

describe("embed boot loading", () => {
  it("projects a YAML host's loading none into the embed shell", () => {
    expect(embed(yamlHost("{loading: none}"), record()).client.chrome.loading).toBe("none");
  });
  it("projects a YAML host's loading brand into the embed shell", () => {
    expect(embed(yamlHost("{loading: brand}"), record()).client.chrome.loading).toBe("brand");
  });
  it("accepts loading on a registry-only record", () => {
    expect(embed(null, record({ loading: "none" })).client.chrome.loading).toBe("none");
  });
  it("lets an explicit record loading win over the YAML host", () => {
    expect(embed(yamlHost("{loading: brand}"), record({ loading: "none" })).client.chrome.loading).toBe("none");
  });
  it("keeps the banner default when nothing sets loading", () => {
    expect(embed(null, record()).client.chrome.loading).toBe("banner");
    expect(embed(yamlHost("{}"), record()).client.chrome.loading).toBe("banner");
  });
  it("keeps the client payload unchanged for the default and carries a non-default", () => {
    expect("loading" in embed(null, record()).tenant).toBe(false);
    expect("loading" in embed(yamlHost("{loading: banner}"), record()).tenant).toBe(false);
    expect(embed(yamlHost("{loading: none}"), record()).tenant.loading).toBe("none");
  });
  it("rejects an unknown record loading value", () => {
    expect(() => parseEmbedTenants(record({ loading: "sparkles" }))).toThrow(/loading/);
  });
});
