import { describe, it, expect, afterEach, vi } from "vitest";
import {
  parseEmbedTenants,
  normalizeEmbedHost,
  resolveEmbedTenantByHost,
  resetEmbedTenantRegistryForTests,
  DIGIQUANT_DASHBOARD_EMBED_HOST,
  isDigiquantDashboardTenantConfig,
  isPlanTierSatisfied,
} from "./embed-tenants";

const VALID = JSON.stringify({
  "tenantastream.com": {
    slug: "tenantastream",
    aliases: ["www.tenantastream.com", "dev.tenanta.stream"],
    backend: {
      type: "foundry",
      projectEndpoint: "https://example.services.ai.azure.com",
      agentName: "agent",
    },
    gateMode: "ungated",
    theme: "light",
    accent: { color: "#b5562b", foreground: "#fff7f2" },
    attribution: true,
    token: "tenantastream-secret",
  },
});

afterEach(() => {
  vi.unstubAllEnvs();
  resetEmbedTenantRegistryForTests();
});

describe("normalizeEmbedHost", () => {
  it("extracts hostnames from origins, URLs, and bare hosts", () => {
    expect(normalizeEmbedHost("https://Dev.tenantaStream.com")).toBe("dev.tenantastream.com");
    expect(normalizeEmbedHost("https://dev.tenantastream.com/chat/page")).toBe("dev.tenantastream.com");
    expect(normalizeEmbedHost("tenantastream.com")).toBe("tenantastream.com");
    expect(normalizeEmbedHost("localhost:8080")).toBe("localhost");
    expect(normalizeEmbedHost("")).toBeNull();
    expect(normalizeEmbedHost(null)).toBeNull();
  });
});

describe("parseEmbedTenants", () => {
  it("parses a registry palette id on an embed tenant", () => {
    const base = JSON.parse(VALID) as Record<string, Record<string, unknown>>;
    const [host] = Object.keys(base);
    base[host].palette = "github";
    expect(parseEmbedTenants(JSON.stringify(base)).get(host)?.palette).toBe("github");
  });

  it("accepts palette default and rejects an unknown id", () => {
    const base = JSON.parse(VALID) as Record<string, Record<string, unknown>>;
    const [host] = Object.keys(base);
    base[host].palette = "default";
    expect(parseEmbedTenants(JSON.stringify(base)).get(host)?.palette).toBe("default");
    base[host].palette = "not-a-palette";
    expect(() => parseEmbedTenants(JSON.stringify(base))).toThrow(/palette must be "default" or one of:/);
  });

  it("accepts tenant colors and refuses a bad hex (tenant-colors.ts)", () => {
    const base = JSON.parse(VALID) as Record<string, Record<string, unknown>>;
    const [host] = Object.keys(base);
    base[host].colors = { light: { background: "#ffffff", link: "#0a58a8" }, dark: { background: "#1b1b1b" } };
    expect(parseEmbedTenants(JSON.stringify(base)).get(host)?.colors).toEqual({
      light: { background: "#ffffff", link: "#0a58a8" },
      dark: { background: "#1b1b1b" },
    });
    base[host].colors = { light: { background: "white" } };
    expect(() => parseEmbedTenants(JSON.stringify(base))).toThrow(/colors\.light\.background/);
  });

  it("refuses bad values for the chrome seed keys", () => {
    const cases: Array<[string, unknown, RegExp]> = [
      ["density", "dense", /density must be/],
      ["effort", "max", /effort must be/],
      ["toolbar", "no", /toolbar must be a boolean/],
      ["scrollbars", "never", /scrollbars must be/],
      ["searchEngine", "bing", /searchEngine is not a known engine/],
    ];
    for (const [key, value, message] of cases) {
      const base = JSON.parse(VALID) as Record<string, Record<string, unknown>>;
      const [host] = Object.keys(base);
      base[host][key] = value;
      expect(() => parseEmbedTenants(JSON.stringify(base)), key).toThrow(message);
    }
  });

  it("keeps valid chrome seed keys", () => {
    const base = JSON.parse(VALID) as Record<string, Record<string, unknown>>;
    const [host] = Object.keys(base);
    Object.assign(base[host], {
      density: "airy",
      effort: "high",
      toolbar: false,
      scrollbars: "auto",
      searchEngine: " Exa ",
    });
    const t = parseEmbedTenants(JSON.stringify(base)).get(host);
    expect(t).toMatchObject({
      density: "airy",
      effort: "high",
      toolbar: false,
      scrollbars: "auto",
      searchEngine: "exa",
    });
  });

  it("ignores a retired fonts key on a registry row (digithings#370)", () => {
    const base = {
      "tenantc.example.com": {
        slug: "tenantc",
        backend: { type: "digigraph" },
        gateMode: "ungated",
        theme: "dark",
        fonts: { heading: "cabin", body: "mulish" },
        token: "tenantc-secret",
      },
    };
    const t = parseEmbedTenants(JSON.stringify(base)).get("tenantc.example.com");
    expect(t?.slug).toBe("tenantc");
    expect(t).not.toHaveProperty("fonts");
  });

  it("returns an empty registry for unset or blank env", () => {
    expect(parseEmbedTenants(undefined).size).toBe(0);
    expect(parseEmbedTenants("  ").size).toBe(0);
  });

  it("parses a valid registry and indexes aliases", () => {
    const reg = parseEmbedTenants(VALID);
    expect(reg.get("tenantastream.com")?.slug).toBe("tenantastream");
    expect(reg.get("www.tenantastream.com")?.slug).toBe("tenantastream");
    expect(reg.get("dev.tenanta.stream")?.backend).toEqual({
      type: "foundry",
      projectEndpoint: "https://example.services.ai.azure.com",
      agentName: "agent",
    });
    expect(reg.get("tenantastream.com")?.theme).toBe("light");
    expect(reg.get("tenantastream.com")?.skin).toBe("base");
  });

  it("keeps operator MCP servers from the env registry", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "tenantb.example.com": {
          slug: "tenantb",
          backend: {
            type: "digigraph",
            digisearchIndex: "tenantb_help",
            vaultPathPrefix: "clients/tenantb-corp",
          },
          gateMode: "ungated",
          token: "first-party-unused",
          mcp: {
            servers: [
              {
                id: "zammad",
                url: "http://zammad-mcp:8770/mcp",
                label: "Zammad tickets",
                default: true,
                token: "edge-test-token",
                authHeader: "x-digi-mcp-key",
                allowedTools: ["search_tickets", "get_ticket"],
                mutatingTools: [],
              },
              {
                id: "digivault",
                url: "http://digivault-mcp:8769/mcp",
                label: "Knowledge vault",
                default: true,
                setup: { path_prefix: "clients/tenantb-corp" },
              },
            ],
            allowUserServers: false,
            allowAddForm: false,
          },
        },
      }),
    );
    expect(reg.get("tenantb.example.com")?.mcp).toEqual({
      servers: [
        {
          id: "zammad",
          url: "http://zammad-mcp:8770/mcp",
          label: "Zammad tickets",
          default: true,
          token: "edge-test-token",
          authHeader: "x-digi-mcp-key",
          allowedTools: ["search_tickets", "get_ticket"],
          mutatingTools: [],
        },
        {
          id: "digivault",
          url: "http://digivault-mcp:8769/mcp",
          label: "Knowledge vault",
          default: true,
          setup: { path_prefix: "clients/tenantb-corp" },
        },
      ],
      allowUserServers: false,
      allowAddForm: false,
    });
  });

  it("keeps an MCP tool allowlist on an operator server row (REF-284)", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "tenantb.example.com": {
          slug: "tenantb",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
          mcp: {
            servers: [
              {
                id: "zammad",
                url: "http://zammad-mcp:8770/mcp",
                // RAW MCP names — bare, never zammad_-prefixed.
                allowedTools: ["list_tickets", "get_ticket"],
              },
              {
                id: "digivault",
                url: "http://digivault-mcp:8769/mcp",
                allowedTools: ["search_vault"],
                mutatingTools: [],
              },
            ],
          },
        },
      }),
    );
    const servers = reg.get("tenantb.example.com")?.mcp?.servers;
    // Exact values, not truthiness: a broken parser that dropped the key would
    // still leave two server rows in place.
    expect(servers?.[0].allowedTools).toEqual(["list_tickets", "get_ticket"]);
    expect(servers?.[1].allowedTools).toEqual(["search_vault"]);
    // Explicit [] is preserved — "nothing on this row mutates".
    expect(servers?.[1].mutatingTools).toEqual([]);
    // Absent keys stay absent, on the row and on the parsed object.
    expect(servers?.[0]).not.toHaveProperty("mutatingTools");
    expect(servers?.[0].mutatingTools).toBeUndefined();
  });

  it("drops an out-of-bounds MCP tool allowlist whole, never truncating it", () => {
    const withAllowed = (allowedTools: unknown) =>
      JSON.stringify({
        "tenantb.example.com": {
          slug: "tenantb",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
          mcp: { servers: [{ id: "zammad", url: "http://zammad-mcp:8770/mcp", allowedTools }] },
        },
      });
    const firstServer = (allowedTools: unknown) =>
      parseEmbedTenants(withAllowed(allowedTools)).get("tenantb.example.com")?.mcp?.servers[0];

    // 257 entries (bound 256): dropped whole, NOT trimmed to 256.
    const tooMany = Array.from({ length: 257 }, (_, i) => `tool_${i}`);
    const many = firstServer(tooMany);
    expect(many).not.toHaveProperty("allowedTools");
    expect(many?.allowedTools).toBeUndefined();

    // A single 65-char entry (bound 64): the whole list goes, not just that name.
    const tooLong = ["a".repeat(65)];
    const long = firstServer(tooLong);
    expect(long).not.toHaveProperty("allowedTools");
    expect(long?.allowedTools).toBeUndefined();

    // A non-string entry also fails closed.
    const nonString = firstServer(["list_tickets", 7]);
    expect(nonString).not.toHaveProperty("allowedTools");
    expect(nonString?.allowedTools).toBeUndefined();

    // Control: a list exactly at both bounds survives intact and in order.
    const atBound = Array.from({ length: 256 }, (_, i) => `t${i}`.padEnd(64, "x"));
    const ok = firstServer(atBound);
    expect(ok?.allowedTools).toHaveLength(256);
    expect(ok?.allowedTools?.[255]).toBe(atBound[255]);
  });

  it("treats an empty allowedTools as absent but preserves an empty mutatingTools", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "tenantb.example.com": {
          slug: "tenantb",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
          mcp: {
            servers: [
              { id: "zammad", url: "http://zammad-mcp:8770/mcp", allowedTools: [], mutatingTools: [] },
            ],
          },
        },
      }),
    );
    const server = reg.get("tenantb.example.com")?.mcp?.servers[0];
    expect(server).not.toHaveProperty("allowedTools");
    expect(server?.allowedTools).toBeUndefined();
    expect(server?.mutatingTools).toEqual([]);
  });

  it("rejects a non-array MCP tool allowlist", () => {
    const withMcp = (mcp: unknown) =>
      JSON.stringify({
        "tenantb.example.com": {
          slug: "tenantb",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
          mcp,
        },
      });
    expect(() =>
      parseEmbedTenants(
        withMcp({ servers: [{ id: "zammad", url: "http://zammad-mcp:8770/mcp", allowedTools: "list_tickets" }] }),
      ),
    ).toThrow(/mcp\.servers\[0\]\.allowedTools must be an array/);
    expect(() =>
      parseEmbedTenants(
        withMcp({ servers: [{ id: "zammad", url: "http://zammad-mcp:8770/mcp", mutatingTools: {} }] }),
      ),
    ).toThrow(/mcp\.servers\[0\]\.mutatingTools must be an array/);
  });

  it("rejects malformed MCP setup values", () => {
    const withMcp = (mcp: unknown) =>
      JSON.stringify({
        "tenantb.example.com": {
          slug: "tenantb",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
          mcp,
        },
      });
    expect(() =>
      parseEmbedTenants(
        withMcp({ servers: [{ id: "v", url: "http://v.test/mcp", setup: ["x"] }] }),
      ),
    ).toThrow(/mcp\.servers\[0\]\.setup must be an object/);
    expect(() =>
      parseEmbedTenants(
        withMcp({ servers: [{ id: "v", url: "http://v.test/mcp", setup: { n: 1 } }] }),
      ),
    ).toThrow(/mcp\.servers\[0\]\.setup\.n must be a string/);
    // An empty map is legal and simply omitted (no setup to forward).
    const reg = parseEmbedTenants(
      withMcp({ servers: [{ id: "v", url: "http://v.test/mcp", setup: {} }] }),
    );
    expect(reg.get("tenantb.example.com")?.mcp?.servers[0]).toEqual({
      id: "v",
      url: "http://v.test/mcp",
    });
  });

  it("rejects malformed MCP server entries", () => {
    const withMcp = (mcp: unknown) =>
      JSON.stringify({
        "tenantb.example.com": {
          slug: "tenantb",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
          mcp,
        },
      });
    expect(() =>
      parseEmbedTenants(withMcp({ servers: [{ id: "BAD ID", url: "http://x.test/mcp" }] })),
    ).toThrow(/mcp\.servers\[0\]\.id/);
    expect(() => parseEmbedTenants(withMcp({ servers: [{ id: "zammad", url: "  " }] }))).toThrow(
      /mcp\.servers\[0\]\.url/,
    );
  });

  it("defaults unset skin to digichat for first-party hosts, base otherwise", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "digithings.ai": {
          slug: "digithings",
          aliases: ["www.digithings.ai"],
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
        },
        "tenantb.example.com": {
          slug: "tenantb",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "tenantb-t",
        },
        "client.example": {
          slug: "acme",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "c",
        },
      }),
    );
    expect(reg.get("digithings.ai")?.skin).toBe("digichat");
    expect(reg.get("www.digithings.ai")?.skin).toBe("digichat");
    expect(reg.get("tenantb.example.com")?.skin).toBe("digichat");
    expect(reg.get("client.example")?.skin).toBe("base");
  });

  it("keeps an explicit first-party skin, including catalog base", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "digithings.ai": {
          slug: "digithings",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
          skin: "base",
        },
      }),
    );
    expect(reg.get("digithings.ai")?.skin).toBe("base");
  });

  it("accepts an official thread skin", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "example.com": {
          slug: "example",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "shh",
          skin: "perplexity",
        },
      }),
    );
    expect(reg.get("example.com")?.skin).toBe("perplexity");
  });

  it("fails closed on unknown thread skin", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            gateMode: "ungated",
            token: "shh",
            skin: "ink",
          },
        }),
      ),
    ).toThrow(/skin/);
  });

  it("defaults theme to dark and attribution to true when omitted", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "example.com": {
          slug: "example",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "turn_limited",
          token: "shh",
        },
      })
    );
    expect(reg.get("example.com")?.theme).toBe("dark");
    expect(reg.get("example.com")?.attribution).toBe(true);
  });

  it("parses digigraph corpus routing fields for tenantb-style tenants", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "tenantb.example.com": {
          slug: "tenantb",
          backend: {
            type: "digigraph",
            digisearchIndex: "tenantb_help",
            vaultPathPrefix: "/clients/tenantb-corp/",
          },
          gateMode: "ungated",
          token: "tenantb-tok",
        },
      })
    );
    expect(reg.get("tenantb.example.com")?.backend).toEqual({
      type: "digigraph",
      digisearchIndex: "tenantb_help",
      vaultPathPrefix: "clients/tenantb-corp",
    });
  });

  it("rejects empty digigraph digisearchIndex", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "tenantb.example.com": {
            slug: "tenantb",
            backend: { type: "digigraph", digisearchIndex: "  " },
            gateMode: "ungated",
            token: "tok",
          },
        })
      )
    ).toThrow(/digisearchIndex/);
  });

  it("throws on malformed JSON", () => {
    expect(() => parseEmbedTenants("{nope")).toThrow(/not valid JSON/);
  });

  it("rejects removed backend types (external-relay, digivault)", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            backend: { type: "external-relay", url: "https://relay.example.com/x" },
            gateMode: "ungated",
            token: "tok",
          },
        })
      )
    ).toThrow(/digigraph.*foundry|foundry.*digigraph/);
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            token: "tok",
            gateMode: "ungated",
            backend: {
              type: "digivault",
              supabaseUrlEnv: "CORE_SUPABASE_URL",
              supabaseAnonKeyEnv: "CORE_SUPABASE_ANON_KEY",
              openRouterKeyEnv: "OPENROUTER_API_KEY",
            },
          },
        })
      )
    ).toThrow(/digigraph.*foundry|foundry.*digigraph/);
  });

  it("parses a foundry backend", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "example.com": {
          slug: "example",
          backend: {
            type: "foundry",
            projectEndpoint: "https://dg-agentic-ai.ai.azure.com/api/projects/dg-agentic-search",
            agentName: "digichat",
          },
          gateMode: "turn_limited",
          token: "shh",
        },
      })
    );
    expect(reg.get("example.com")?.backend).toEqual({
      type: "foundry",
      projectEndpoint: "https://dg-agentic-ai.ai.azure.com/api/projects/dg-agentic-search",
      agentName: "digichat",
    });
  });

  it("parses a foundry maxToolCalls cap and rejects a non-integer", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "example.com": {
          slug: "example",
          backend: {
            type: "foundry",
            projectEndpoint: "https://example.services.ai.azure.com",
            agentName: "digichat",
            maxToolCalls: 4,
          },
          gateMode: "ungated",
          token: "shh",
        },
      }),
    );
    expect(reg.get("example.com")?.backend).toMatchObject({ maxToolCalls: 4 });
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            backend: {
              type: "foundry",
              projectEndpoint: "https://example.services.ai.azure.com",
              agentName: "digichat",
              maxToolCalls: 0,
            },
            gateMode: "ungated",
            token: "shh",
          },
        }),
      ),
    ).toThrow(/maxToolCalls/);
  });

  it("parses shared guardrails and rejects answerAt above pauseAt", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "example.com": {
          slug: "example",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          guardrails: { tokensPerMinute: { user: 80000 }, maxToolCallsPerTurn: 4 },
          gateMode: "ungated",
          token: "shh",
        },
      }),
    );
    expect(reg.get("example.com")?.guardrails).toEqual({
      maxToolCallsPerTurn: 4,
      tokensPerMinute: { user: 80000 },
    });
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            guardrails: { answerAt: 0.9, pauseAt: 0.9 },
            gateMode: "ungated",
            token: "shh",
          },
        }),
      ),
    ).toThrow(/answerAt must be below pauseAt/);
  });

  it("throws on a non-https foundry projectEndpoint", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            backend: {
              type: "foundry",
              projectEndpoint: "http://insecure.example.com/api/projects/x",
              agentName: "digichat",
            },
            gateMode: "ungated",
            token: "tok",
          },
        })
      )
    ).toThrow(/https/);
  });

  it("throws on a foundry backend missing agentName", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            backend: { type: "foundry", projectEndpoint: "https://dg-agentic-ai.ai.azure.com/api/projects/x" },
            gateMode: "ungated",
            token: "tok",
          },
        })
      )
    ).toThrow(/agentName/);
  });

  it("throws on invalid accent hex", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            gateMode: "turn_limited",
            accent: { color: "red", foreground: "#ffffff" },
            token: "tok",
          },
        })
      )
    ).toThrow(/hex/);
  });

  it("throws on a duplicate host/alias", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "a.example.com": {
            slug: "a",
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            gateMode: "turn_limited",
            token: "a-secret",
          },
          "b.example.com": {
            slug: "b",
            aliases: ["a.example.com"],
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            gateMode: "turn_limited",
            token: "b-secret",
          },
        })
      )
    ).toThrow(/duplicate/);
  });

  it("throws when a tenant entry is missing a token", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": { slug: "example", backend: { type: "digigraph" }, gateMode: "turn_limited" },
        })
      )
    ).toThrow(/token/);
  });

  it("throws when a tenant entry's token is an empty string", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            gateMode: "turn_limited",
            token: "   ",
          },
        })
      )
    ).toThrow(/token/);
  });

  it("accepts trial_form as a gate mode", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "example.com": {
          slug: "example",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "trial_form",
          token: "t",
        },
      }),
    );
    expect(reg.get("example.com")?.gateMode).toBe("trial_form");
  });

  it("accepts view/thinking modes and rejects unknown values", () => {
    const entry = (keys: Record<string, unknown>) =>
      JSON.stringify({
        "example.com": {
          slug: "example",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "turn_limited",
          token: "t",
          ...keys,
        },
      });
    const reg = parseEmbedTenants(entry({ view: "verbose", thinking: "open" }));
    expect(reg.get("example.com")?.view).toBe("verbose");
    expect(reg.get("example.com")?.thinking).toBe("open");
    expect(() => parseEmbedTenants(entry({ view: "expanded" }))).toThrow(/view/);
    expect(() => parseEmbedTenants(entry({ thinking: "yes" }))).toThrow(/thinking/);
  });

  it("folds a tenant that still carries the retired hidden view", () => {
    // `hidden` described the one-line trace; the folded chain shows that line
    // as its header now, so the tenant means the titles only.
    const reg = parseEmbedTenants(
      JSON.stringify({
        "example.com": {
          slug: "example",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "turn_limited",
          token: "t",
          view: "hidden",
        },
      }),
    );
    expect(reg.get("example.com")?.view).toBe("quiet");
  });

  it("throws on an invalid gateMode or theme", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": { slug: "example", backend: { type: "digigraph" }, gateMode: "open", token: "t" },
        })
      )
    ).toThrow(/gateMode/);
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            gateMode: "ungated",
            theme: "midnight",
            token: "t",
          },
        })
      )
    ).toThrow(/theme/);
  });

  it("throws when lockedContact is not a string", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            gateMode: "turn_limited",
            token: "t",
            lockedContact: 123,
          },
        })
      )
    ).toThrow(/lockedContact/);
  });

  it("parses a valid lockedContact", () => {
    vi.stubEnv(
      "DIGICHAT_EMBED_TENANTS",
      JSON.stringify({
        "example.com": {
          slug: "example",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "turn_limited",
          token: "t",
          lockedContact: "info@example.com",
        },
      })
    );
    resetEmbedTenantRegistryForTests();
    expect(resolveEmbedTenantByHost("example.com")?.lockedContact).toBe("info@example.com");
  });

  it("accepts only an https full-trial URL, with no client value baked in", () => {
    const registry = (fullTrialUrl: unknown) =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            backend: { type: "digigraph" },
            gateMode: "trial_form",
            token: "t",
            fullTrialUrl,
          },
        }),
      );
    expect(registry("https://example.com/full-trial").get("example.com")?.fullTrialUrl).toBe(
      "https://example.com/full-trial",
    );
    expect(() => registry("http://example.com/full-trial")).toThrow(/fullTrialUrl/);
    expect(() => registry("javascript:alert(1)")).toThrow(/fullTrialUrl/);
    expect(() => registry("not a url")).toThrow(/fullTrialUrl/);
    expect(() => registry(42)).toThrow(/fullTrialUrl/);
    expect(() => registry(`https://example.com/${"a".repeat(2048)}`)).toThrow(/fullTrialUrl/);
  });

  describe("activityDetail", () => {
    const entry = (extra: Record<string, unknown> = {}) =>
      JSON.stringify({
        "tenant.example": {
          slug: "tenant",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "tok",
          ...extra,
        },
      });

    // Conservative by construction: a tenant nobody configured must not stream
    // retrieved document titles to anonymous visitors.
    it("defaults to labels when unspecified", () => {
      const cfg = parseEmbedTenants(entry()).get("tenant.example")!;
      expect(cfg.activityDetail).toBe("labels");
    });

    it("accepts each valid level", () => {
      for (const level of ["off", "labels", "full"] as const) {
        const cfg = parseEmbedTenants(entry({ activityDetail: level })).get("tenant.example")!;
        expect(cfg.activityDetail).toBe(level);
      }
    });

    it("rejects an unknown level at startup rather than silently downgrading", () => {
      expect(() => parseEmbedTenants(entry({ activityDetail: "verbose" }))).toThrow(
        /activityDetail must be/
      );
    });
  });

  it("parses showByok, layout independent of gateMode", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "digithings.ai": {
          slug: "digithings",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          showByok: true,
          layout: "page",
          activityDetail: "full",
          token: "t",
        },
      }),
    );
    const t = reg.get("digithings.ai")!;
    expect(t.gateMode).toBe("ungated");
    expect(t.showByok).toBe(true);
    expect(t.layout).toBe("page");
    expect(t.skin).toBe("digichat");
  });

  it("parses llmAccess free_then_byok for digithings-style tenants", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "digithings.ai": {
          slug: "digithings",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          showByok: true,
          llmAccess: "free_then_byok",
          token: "t",
        },
      }),
    );
    expect(reg.get("digithings.ai")!.llmAccess).toBe("free_then_byok");
  });

  it("parses llmAccess backend_only for foundry / tenanta-style tenants", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "tenantastream.com": {
          slug: "tenanta",
          backend: {
            type: "foundry",
            projectEndpoint: "https://example.services.ai.azure.com",
            agentName: "agent",
          },
          gateMode: "trial_form",
          showByok: false,
          llmAccess: "backend_only",
          token: "t",
        },
      }),
    );
    const t = reg.get("tenantastream.com")!;
    expect(t.llmAccess).toBe("backend_only");
    expect(t.showByok).toBe(false);
  });

  it("rejects invalid llmAccess", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "ex",
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            gateMode: "ungated",
            llmAccess: "paid_only",
            token: "t",
          },
        }),
      ),
    ).toThrow(/llmAccess must be/);
  });

  it("rejects invalid layout", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "ex",
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            gateMode: "ungated",
            layout: "fullscreen",
            token: "t",
          },
        }),
      ),
    ).toThrow(/layout/);
  });

  it("omits UI flags when absent (callers default)", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "example.com": {
          slug: "ex",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
        },
      }),
    );
    const t = reg.get("example.com")!;
    expect(t.showByok).toBeUndefined();
    expect(t.layout).toBeUndefined();
  });

  it("accepts showLanguageSelector: false", () => {
    const registry = parseEmbedTenants(
      JSON.stringify({
        "example.com": {
          slug: "example",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
          showLanguageSelector: false,
        },
      }),
    );
    expect(registry.get("example.com")?.showLanguageSelector).toBe(false);
  });

  it("rejects a non-boolean showLanguageSelector", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            gateMode: "ungated",
            token: "t",
            showLanguageSelector: "yes",
          },
        }),
      ),
    ).toThrow(/showLanguageSelector must be a boolean/);
  });

  it("accepts showContextMeter on any slug and rejects a non-boolean", () => {
    const on = parseEmbedTenants(
      JSON.stringify({
        "digithings.ai": {
          slug: "digithings",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
          showContextMeter: true,
        },
      }),
    );
    expect(on.get("digithings.ai")?.showContextMeter).toBe(true);
    const off = parseEmbedTenants(
      JSON.stringify({
        "www.digithings.ai": {
          slug: "digithings-ai",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
          showContextMeter: false,
        },
      }),
    );
    expect(off.get("www.digithings.ai")?.showContextMeter).toBe(false);
    // Any tenant may opt in explicitly: synthetic-oem is not a house slug.
    const oemTenant = parseEmbedTenants(
      JSON.stringify({
        "dev.synthetic-oem.stream": {
          slug: "synthetic-oem-dev",
          backend: { type: "digigraph" },
          gateMode: "ungated",
          token: "t",
          showContextMeter: true,
        },
      }),
    );
    expect(oemTenant.get("dev.synthetic-oem.stream")?.showContextMeter).toBe(true);
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "digithings.ai": {
            slug: "digithings",
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            gateMode: "ungated",
            token: "t",
            showContextMeter: "yes",
          },
        }),
      ),
    ).toThrow(/showContextMeter must be a boolean/);
    const unset = parseEmbedTenants(
      JSON.stringify({
        "example.com": {
          slug: "example",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
        },
      }),
    );
    expect(unset.get("example.com")?.showContextMeter).toBeUndefined();
  });

  it("reads the composer providerLabel and agentLabel as strings", () => {
    const registry = parseEmbedTenants(
      JSON.stringify({
        "dev.synthetic-oem.stream": {
          slug: "synthetic-oem-dev",
          backend: { type: "digigraph" },
          gateMode: "ungated",
          token: "t",
          providerLabel: "azure-openai",
          agentLabel: "synthetic-oem-docs",
        },
      }),
    );
    expect(registry.get("dev.synthetic-oem.stream")?.providerLabel).toBe("azure-openai");
    expect(registry.get("dev.synthetic-oem.stream")?.agentLabel).toBe("synthetic-oem-docs");
    for (const key of ["providerLabel", "agentLabel"]) {
      expect(() =>
        parseEmbedTenants(
          JSON.stringify({
            "dev.synthetic-oem.stream": {
              slug: "synthetic-oem-dev",
              backend: { type: "digigraph" },
              gateMode: "ungated",
              token: "t",
              [key]: 1,
            },
          }),
        ),
      ).toThrow(new RegExp(`${key} must be a string`));
    }
  });

  it("leaves showLanguageSelector undefined when unset", () => {
    const registry = parseEmbedTenants(
      JSON.stringify({
        "example.com": {
          slug: "example",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
        },
      }),
    );
    expect(registry.get("example.com")?.showLanguageSelector).toBeUndefined();
  });

  it("accepts pageContext off/silent/visible and leaves it undefined when unset", () => {
    const registry = parseEmbedTenants(
      JSON.stringify({
        "example.com": {
          slug: "example",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
          pageContext: "silent",
        },
      }),
    );
    expect(registry.get("example.com")?.pageContext).toBe("silent");
    const unset = parseEmbedTenants(
      JSON.stringify({
        "example.org": {
          slug: "example",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "t",
        },
      }),
    );
    expect(unset.get("example.org")?.pageContext).toBeUndefined();
  });

  it("rejects an unknown pageContext", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "example.com": {
            slug: "example",
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            gateMode: "ungated",
            token: "t",
            pageContext: "hidden",
          },
        }),
      ),
    ).toThrow(/pageContext must be "off", "silent", or "visible"/);
  });

  it("accepts a gate block with an https consumeUrl", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "dev.tenanta.stream": {
          slug: "tenanta",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "trial_form",
          token: "t",
          gate: { consumeUrl: "https://api.test/consume" },
        },
      }),
    );
    expect(reg.get("dev.tenanta.stream")?.gate?.consumeUrl).toBe("https://api.test/consume");
  });

  it("rejects a gate whose consumeUrl is not https", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          "dev.tenanta.stream": {
            slug: "tenanta",
            backend: { type: "digigraph" },
          token: "test-token-not-secret",
            gateMode: "trial_form",
            token: "t",
            gate: { consumeUrl: "http://api.test/consume" },
          },
        }),
      ),
    ).toThrow(/consumeUrl/);
  });

  it("leaves gate undefined when absent", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        "dev.tenanta.stream": {
          slug: "tenanta",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "trial_form",
          token: "t",
        },
      }),
    );
    expect(reg.get("dev.tenanta.stream")?.gate).toBeUndefined();
  });
});

describe("resolveEmbedTenantByHost", () => {
  it("resolves via the env-backed registry, including origins and aliases", () => {
    vi.stubEnv("DIGICHAT_EMBED_TENANTS", VALID);
    resetEmbedTenantRegistryForTests();
    expect(resolveEmbedTenantByHost("https://www.tenantastream.com")?.slug).toBe("tenantastream");
    expect(resolveEmbedTenantByHost("https://unknown.example.com")).toBeNull();
    expect(resolveEmbedTenantByHost(null)).toBeNull();
  });
});

describe("digiquant dashboard tenant contract (#3662)", () => {
  const dashboardEntry = {
    slug: "digiquant-dashboard",
    aliases: ["www.digiquant.io"],
    backend: { type: "digigraph" },
    gateMode: "ungated",
    llmAccess: "operator",
    showByok: true,
    requiredPlanTier: "desk",
    token: "dash-secret",
  };

  it("accepts the canonical digiquant.io entry: ungated + operator + showByok true, no gate", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({ [DIGIQUANT_DASHBOARD_EMBED_HOST]: dashboardEntry }),
    );
    const cfg = reg.get("digiquant.io");
    expect(cfg?.slug).toBe("digiquant-dashboard");
    // www alias rides the same entry.
    expect(reg.get("www.digiquant.io")).toBe(cfg);
    expect(isDigiquantDashboardTenantConfig(cfg!)).toBe(true);
  });

  it("showByok is true on digiquant.io tenant config", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({ [DIGIQUANT_DASHBOARD_EMBED_HOST]: dashboardEntry }),
    );
    const cfg = reg.get("digiquant.io")!;
    expect(cfg.showByok).toBe(true);
  });

  it("rejects turn_limited: Desk+ must never be capped at free-3", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        [DIGIQUANT_DASHBOARD_EMBED_HOST]: {
          ...dashboardEntry,
          gateMode: "turn_limited",
        },
      }),
    );
    expect(isDigiquantDashboardTenantConfig(reg.get("digiquant.io")!)).toBe(false);
  });

  it("rejects trial_form: baseline gets an upgrade CTA, not free-3 then lock", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        [DIGIQUANT_DASHBOARD_EMBED_HOST]: {
          ...dashboardEntry,
          gateMode: "trial_form",
        },
      }),
    );
    expect(isDigiquantDashboardTenantConfig(reg.get("digiquant.io")!)).toBe(false);
  });

  it("rejects free_then_byok: dashboard spend rides operator keys, not visitor BYOK", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        [DIGIQUANT_DASHBOARD_EMBED_HOST]: {
          ...dashboardEntry,
          llmAccess: "free_then_byok",
        },
      }),
    );
    expect(isDigiquantDashboardTenantConfig(reg.get("digiquant.io")!)).toBe(false);
  });

  it("rejects a gate.consumeUrl: no per-message server quota for entitled users", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        [DIGIQUANT_DASHBOARD_EMBED_HOST]: {
          ...dashboardEntry,
          gate: { consumeUrl: "https://api.test/consume" },
        },
      }),
    );
    expect(isDigiquantDashboardTenantConfig(reg.get("digiquant.io")!)).toBe(false);
  });

  it("rejects a missing llmAccess: the contract must be explicit, not defaulted", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        [DIGIQUANT_DASHBOARD_EMBED_HOST]: {
          slug: "digiquant-dashboard",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          token: "dash-secret",
        },
      }),
    );
    expect(isDigiquantDashboardTenantConfig(reg.get("digiquant.io")!)).toBe(false);
  });

  it("rejects when requiredPlanTier is absent — fail closed (#3662)", () => {
    const reg = parseEmbedTenants(
      JSON.stringify({
        [DIGIQUANT_DASHBOARD_EMBED_HOST]: {
          slug: "digiquant-dashboard",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          gateMode: "ungated",
          llmAccess: "operator",
          showByok: true,
          token: "dash-secret",
        },
      }),
    );
    expect(isDigiquantDashboardTenantConfig(reg.get("digiquant.io")!)).toBe(false);
  });

  it("rejects when requiredPlanTier is free or brief — baseline must not bypass Desk+", () => {
    for (const tier of ["free", "brief"]) {
      expect(() =>
        parseEmbedTenants(
          JSON.stringify({
            [DIGIQUANT_DASHBOARD_EMBED_HOST]: {
              ...dashboardEntry,
              requiredPlanTier: tier,
            },
          }),
        ),
      ).toThrow(/requiredPlanTier must be/);
    }
  });

  it("accepts requiredPlanTier desk, studio, enterprise", () => {
    for (const tier of ["desk", "studio", "enterprise"]) {
      const reg = parseEmbedTenants(
        JSON.stringify({
          [DIGIQUANT_DASHBOARD_EMBED_HOST]: {
            ...dashboardEntry,
            requiredPlanTier: tier,
          },
        }),
      );
      expect(isDigiquantDashboardTenantConfig(reg.get("digiquant.io")!)).toBe(true);
    }
  });

  it("rejects an invalid requiredPlanTier value", () => {
    expect(() =>
      parseEmbedTenants(
        JSON.stringify({
          [DIGIQUANT_DASHBOARD_EMBED_HOST]: {
            ...dashboardEntry,
            requiredPlanTier: "premium",
          },
        }),
      ),
    ).toThrow(/requiredPlanTier must be/);
  });
});

describe("isPlanTierSatisfied", () => {
  const deskCfg = { requiredPlanTier: "desk" as const } as import("./embed-tenants").EmbedTenantConfig;

  it("returns true when no requiredPlanTier is set", () => {
    expect(isPlanTierSatisfied(null, null)).toBe(true);
    expect(isPlanTierSatisfied({} as never, "free")).toBe(true);
  });

  it("denies when callerTier is absent", () => {
    expect(isPlanTierSatisfied(deskCfg, null)).toBe(false);
    expect(isPlanTierSatisfied(deskCfg, undefined)).toBe(false);
  });

  it("denies free and brief for desk+ requirement", () => {
    expect(isPlanTierSatisfied(deskCfg, "free")).toBe(false);
    expect(isPlanTierSatisfied(deskCfg, "brief")).toBe(false);
  });

  it("allows desk, studio, enterprise for desk+ requirement", () => {
    expect(isPlanTierSatisfied(deskCfg, "desk")).toBe(true);
    expect(isPlanTierSatisfied(deskCfg, "studio")).toBe(true);
    expect(isPlanTierSatisfied(deskCfg, "enterprise")).toBe(true);
  });

  it("denies unknown/spoofed tier strings", () => {
    expect(isPlanTierSatisfied(deskCfg, "premium")).toBe(false);
    expect(isPlanTierSatisfied(deskCfg, "")).toBe(false);
  });
});

describe("lockSessionControls (REF-1210)", () => {
  const entry = (lock: unknown) => ({
    "example.com": {
      slug: "example",
      backend: { type: "digigraph" as const },
      gateMode: "ungated" as const,
      token: "t",
      ...(lock === undefined ? {} : { lockSessionControls: lock }),
    },
  });

  it("parses true and keeps it out of the client projection", () => {
    const registry = parseEmbedTenants(JSON.stringify(entry(true)));
    expect(registry.get("example.com")?.lockSessionControls).toBe(true);
  });

  it("leaves the flag unset when absent or false", () => {
    expect(parseEmbedTenants(JSON.stringify(entry(undefined))).get("example.com")?.lockSessionControls).toBeUndefined();
    expect(parseEmbedTenants(JSON.stringify(entry(false))).get("example.com")?.lockSessionControls).toBeUndefined();
  });

  it("rejects a non-boolean value", () => {
    expect(() => parseEmbedTenants(JSON.stringify(entry("yes")))).toThrow(/lockSessionControls/);
  });
});

describe("embedTenantRefusesByok", () => {
  it("refuses a visitor key on an operator tenant without the BYOK surface", async () => {
    const { embedTenantRefusesByok } = await import("./embed-tenants");
    expect(embedTenantRefusesByok({ llmAccess: "operator" })).toBe(true);
    expect(embedTenantRefusesByok({ llmAccess: "operator", showByok: false })).toBe(true);
  });

  it("refuses a visitor key on any tenant that switched BYOK off", async () => {
    const { embedTenantRefusesByok } = await import("./embed-tenants");
    expect(embedTenantRefusesByok({ llmAccess: "free_then_byok", showByok: false })).toBe(true);
  });

  it("keeps BYOK where the tenant offers it or is not operator-paid", async () => {
    const { embedTenantRefusesByok } = await import("./embed-tenants");
    expect(embedTenantRefusesByok({ llmAccess: "operator", showByok: true })).toBe(false);
    expect(embedTenantRefusesByok({ llmAccess: "free_then_byok", showByok: true })).toBe(false);
    expect(embedTenantRefusesByok({ llmAccess: "free_then_byok" })).toBe(false);
    expect(embedTenantRefusesByok(null)).toBe(false);
  });
});

describe("tools.exclusive", () => {
  it("parses an exclusive catalog and carries it onto the deployment", async () => {
    const { parseEmbedTenants } = await import("./embed-tenants");
    const { embedTenantToDeployment } = await import("./deploy-config/loader");
    const reg = parseEmbedTenants(
      JSON.stringify({
        "chat.example.com": {
          slug: "example",
          gateMode: "ungated",
          llmAccess: "operator",
          backend: { type: "digigraph" },
          token: "test-token-not-secret",
          webSearch: true,
          tools: { allowUserToggle: false, exclusive: true, catalog: [] },
          mcp: { servers: [], allowUserServers: false, allowAddForm: false },
        },
      }),
    );
    const cfg = reg.get("chat.example.com")!;
    expect(cfg.tools?.exclusive).toBe(true);
    const dep = embedTenantToDeployment(cfg);
    expect(dep.tools?.exclusive).toBe(true);
    expect(dep.tools?.catalog.map((t) => t.id)).toEqual(["web_search"]);
    expect(dep.mcp?.allowUserServers).toBe(false);
  });
});

/**
 * Per-trial Foundry agent routing in the env registry (DigiChat 2.7.1). The
 * registry arm mirrors the deployment schema: exactly one of `agentName` and
 * `agentNameTemplate`, and a template must carry the `{trialId}` placeholder.
 */
describe("DIGICHAT_EMBED_TENANTS foundry agentNameTemplate", () => {
  function registry(backend: Record<string, unknown>): string {
    return JSON.stringify({
      "trial.example.com": {
        slug: "trial",
        backend: {
          type: "foundry",
          projectEndpoint: "https://dg-agentic-trials-shared.services.ai.azure.com/projects/synthetic-oem-trial-chat",
          ...backend,
        },
        gateMode: "ungated",
        token: "tok",
      },
    });
  }

  it("parses a template-only foundry backend", () => {
    const reg = parseEmbedTenants(registry({ agentNameTemplate: "trial-{trialId}" }));
    expect(reg.get("trial.example.com")?.backend).toEqual({
      type: "foundry",
      projectEndpoint: "https://dg-agentic-trials-shared.services.ai.azure.com/projects/synthetic-oem-trial-chat",
      agentNameTemplate: "trial-{trialId}",
    });
  });

  it("refuses both agentName and agentNameTemplate on one row", () => {
    expect(() =>
      parseEmbedTenants(registry({ agentName: "a", agentNameTemplate: "trial-{trialId}" })),
    ).toThrow(/exactly one/);
  });

  it("requires the literal {trialId} placeholder", () => {
    expect(() => parseEmbedTenants(registry({ agentNameTemplate: "trial-agent" }))).toThrow(
      /\{trialId\}/,
    );
  });

  it("refuses a REPLACE- placeholder in the template", () => {
    expect(() =>
      parseEmbedTenants(registry({ agentNameTemplate: "trial-REPLACE-AGENT-{trialId}" })),
    ).toThrow(/REPLACE-/);
  });
});
