import { describe, expect, it, vi } from "vitest";
import { readFileSync, readdirSync } from "node:fs";
import { resolve } from "node:path";
import { load as loadYaml } from "js-yaml";
import { loadDigichatConfig, materializeDigichatConfig } from "./loader";
import {
  allowlistModelId,
  BootLoadingSchema,
  disclosureDefaultOpen,
  disclosureIsLocked,
  disclosureIsVisible,
  GateSchema,
  parseDigichatConfig,
  resolveHouseModelSelection,
  deploymentRateLimitEnabled,
  premiumModelsHeader,
  routerModelsHeader,
  welcomeTitle,
} from "./schema";
import { allowedForceTools } from "./force-tool";
import { resolveBootLabVariant } from "@digithings-ai/ui/chat/boot-lab";
import { THREAD_SKINS } from "@digithings-ai/ui/chat/skins";

const configDir = resolve(__dirname, "../../../config");
const examplesDir = resolve(configDir, "examples");

describe("DigichatConfigSchema", () => {
  it("parses a minimal single deployment", () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
      },
    });
    expect(cfg.deployment?.slug).toBe("acme");
    expect(cfg.deployment?.chrome.mode).toBe("embed");
    expect(cfg.deployment?.persistence).toBe("none");
    expect(cfg.deployment?.auth).toBe("anonymous");
    expect(cfg.deployment?.features.view).toBe("balanced");
    expect(cfg.deployment?.features.thinking).toBe("auto");
    expect(cfg.deployment?.features.density).toBe("default");
    expect(cfg.deployment?.features.effort).toBe("medium");
    expect(cfg.deployment?.chrome.toolbar).toBe(true);
    expect(cfg.deployment?.chrome.scrollbars).toBe("always");
    expect(cfg.deployment?.chrome.loading).toBe("banner");
    expect(cfg.deployment?.chrome.palette).toBeUndefined();
    expect(cfg.deployment?.chrome.defaultLanguage).toBe("en");
    expect(cfg.deployment?.chrome.transcript.userAlign).toBe("right");
    expect(cfg.deployment?.chrome.skin).toBe("base");
    expect(cfg.deployment?.cli.enabled).toBe(false);
    expect(cfg.deployment?.models.available).toEqual([]);
    expect(cfg.deployment?.gate.activityDetail).toBe("labels");
    expect(cfg.deployment?.features.attachments).toBe(true);
    expect(cfg.deployment?.features.pageContext).toBe("visible");
  });

  it("accepts pageContext modes and fails closed on unknown values", () => {
    const silent = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        features: { pageContext: "silent" },
      },
    });
    expect(silent.deployment?.features.pageContext).toBe("silent");
    const off = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        features: { pageContext: "off" },
      },
    });
    expect(off.deployment?.features.pageContext).toBe("off");
    expect(() =>
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "acme",
          backend: { type: "digigraph" },
          features: { pageContext: "hidden" },
        },
      }),
    ).toThrow(/pageContext/);
  });

  it("folds legacy reasoning/toolCalls disclosure keys onto view/thinking", () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        features: { reasoning: true, toolCalls: false },
      },
    });
    expect(cfg.deployment?.features.view).toBe("quiet");
    expect(cfg.deployment?.features.thinking).toBe("collapsed");

    const expanded = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        features: { reasoning: "expanded", toolCalls: "locked_open" },
      },
    });
    expect(expanded.deployment?.features.view).toBe("verbose");
    expect(expanded.deployment?.features.thinking).toBe("open");
  });

  it("folds the retired view ids forward", () => {
    const quiet = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        features: { view: "compact" },
      },
    });
    expect(quiet.deployment?.features.view).toBe("quiet");

    const verbose = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        features: { view: "detailed" },
      },
    });
    expect(verbose.deployment?.features.view).toBe("verbose");

    // `hidden` was the one-line level; the folded chain shows that line as
    // its header now, so a config that still says it means the titles only.
    const hidden = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        features: { view: "hidden" },
      },
    });
    expect(hidden.deployment?.features.view).toBe("quiet");
  });

  it("accepts view/thinking modes and cli.enabled", () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        features: { view: "verbose", thinking: "open" },
        chrome: { defaultLanguage: "de", transcript: { userAlign: "left" } },
        models: {
          default: "gpt-4o-mini",
          available: ["gpt-4o-mini", "gpt-4o"],
          allowPicker: true,
        },
        cli: { enabled: true },
      },
    });
    expect(cfg.deployment?.features.view).toBe("verbose");
    expect(cfg.deployment?.features.thinking).toBe("open");
    expect(cfg.deployment?.chrome.defaultLanguage).toBe("de");
    expect(cfg.deployment?.chrome.transcript.userAlign).toBe("left");
    expect(cfg.deployment?.cli.enabled).toBe(true);
    expect(cfg.deployment?.models.available).toEqual(["gpt-4o-mini", "gpt-4o"]);
  });

  it("accepts the retired chrome.fonts livery key and drops it (digithings#370)", () => {
    // Geist Mono is the one face, so the key changes nothing; a deploy YAML that
    // still carries it must keep loading rather than fail the strict object.
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        chrome: { fonts: { heading: "cabin", body: "mulish" } },
      },
    });
    expect(cfg.deployment?.chrome).not.toHaveProperty("fonts");
    expect(cfg.deployment?.slug).toBe("acme");
  });

  it("coerces chrome.welcome strings and objects", () => {
    const asString = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        chrome: { welcome: "Ask about docs" },
      },
    });
    expect(asString.deployment?.chrome.welcome).toEqual({ title: "Ask about docs" });
    const asObject = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        chrome: {
          welcome: {
            title: "digichat",
            body: "Scoped to this deployment.",
          },
        },
      },
    });
    expect(asObject.deployment?.chrome.welcome).toEqual({
      title: "digichat",
      body: "Scoped to this deployment.",
    });
  });

  it("fails closed on missing deployment and hosts", () => {
    expect(() => parseDigichatConfig({ version: 1 })).toThrow(/deployment or at least one hosts/);
  });

  it("fails closed on invalid chrome.mode", () => {
    expect(() =>
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "x",
          chrome: { mode: "popup" },
          backend: { type: "digigraph" },
        },
      }),
    ).toThrow(/chrome/);
  });

  it("accepts a chrome.loading boot animation and fails closed on unknown ones", () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "x",
        chrome: { loading: "tooltask" },
        backend: { type: "digigraph" },
      },
    });
    expect(cfg.deployment?.chrome.loading).toBe("tooltask");
    // The pre-banner welcome loader stays reachable as an explicit opt-out.
    expect(
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "x",
          chrome: { loading: "classic" },
          backend: { type: "digigraph" },
        },
      }).deployment?.chrome.loading,
    ).toBe("classic");
    expect(() =>
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "x",
          chrome: { loading: "spinner9000" },
          backend: { type: "digigraph" },
        },
      }),
    ).toThrow(/chrome/);
  });

  it("keeps every config loading value wired to a real boot-lab variant", () => {
    for (const value of BootLoadingSchema.options) {
      // `none` is not a boot-lab variant. Unknown strings fall back to the
      // banner inside the resolver; that fallback is not this mode's contract.
      if (value === "none") continue;
      // `classic` is the documented opt-out to the pre-banner loader.
      expect(resolveBootLabVariant(value)).toBe(value === "classic" ? null : value);
    }
  });

  it("accepts loading none and a hidden attribution outside the oss image", () => {
    const prev = process.env.DIGICHAT_EDITION;
    delete process.env.DIGICHAT_EDITION;
    try {
      const cfg = parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "acme",
          chrome: { loading: "none", attribution: false },
          backend: { type: "digigraph" },
        },
      });
      expect(cfg.deployment?.chrome.loading).toBe("none");
      expect(cfg.deployment?.chrome.attribution).toBe(false);
    } finally {
      if (prev === undefined) delete process.env.DIGICHAT_EDITION;
      else process.env.DIGICHAT_EDITION = prev;
    }
  });

  it("rejects loading none and pins attribution when DIGICHAT_EDITION=oss", () => {
    const prev = process.env.DIGICHAT_EDITION;
    process.env.DIGICHAT_EDITION = "oss";
    try {
      expect(() =>
        parseDigichatConfig({
          version: 1,
          deployment: {
            slug: "acme",
            chrome: { loading: "none" },
            backend: { type: "digigraph" },
          },
        }),
      ).toThrow(/not permitted when DIGICHAT_EDITION=oss/);
      const hidden = parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "acme",
          chrome: { attribution: false, loading: "spinner" },
          backend: { type: "digigraph" },
        },
      });
      expect(hidden.deployment?.chrome.attribution).toBe(true);
      expect(hidden.deployment?.chrome.loading).toBe("spinner");
      const omitted = parseDigichatConfig({
        version: 1,
        deployment: { slug: "acme", backend: { type: "digigraph" } },
      });
      expect(omitted.deployment?.chrome.attribution).toBe(true);
      expect(omitted.deployment?.chrome.loading).toBe("banner");
    } finally {
      if (prev === undefined) delete process.env.DIGICHAT_EDITION;
      else process.env.DIGICHAT_EDITION = prev;
    }
  });

  it("reads the public client mirror when the server name is unset", () => {
    const prevServer = process.env.DIGICHAT_EDITION;
    const prevClient = process.env.NEXT_PUBLIC_DIGICHAT_EDITION;
    delete process.env.DIGICHAT_EDITION;
    process.env.NEXT_PUBLIC_DIGICHAT_EDITION = "oss";
    try {
      expect(() =>
        parseDigichatConfig({
          version: 1,
          deployment: {
            slug: "acme",
            chrome: { loading: "none" },
            backend: { type: "digigraph" },
          },
        }),
      ).toThrow(/not permitted when DIGICHAT_EDITION=oss/);
      const hidden = parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "acme",
          chrome: { attribution: false },
          backend: { type: "digigraph" },
        },
      });
      expect(hidden.deployment?.chrome.attribution).toBe(true);
    } finally {
      if (prevServer === undefined) delete process.env.DIGICHAT_EDITION;
      else process.env.DIGICHAT_EDITION = prevServer;
      if (prevClient === undefined) delete process.env.NEXT_PUBLIC_DIGICHAT_EDITION;
      else process.env.NEXT_PUBLIC_DIGICHAT_EDITION = prevClient;
    }
  });

  it("lets an explicit default edition ignore an oss environment", () => {
    const prev = process.env.DIGICHAT_EDITION;
    process.env.DIGICHAT_EDITION = "oss";
    try {
      const cfg = parseDigichatConfig(
        {
          version: 1,
          deployment: {
            slug: "acme",
            chrome: { loading: "none", attribution: false },
            backend: { type: "digigraph" },
          },
        },
        "digichat config",
        { edition: "default" },
      );
      expect(cfg.deployment?.chrome.loading).toBe("none");
      expect(cfg.deployment?.chrome.attribution).toBe(false);
    } finally {
      if (prev === undefined) delete process.env.DIGICHAT_EDITION;
      else process.env.DIGICHAT_EDITION = prev;
    }
  });

  it("accepts official thread skins and fails closed on unknown ones", () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        chrome: { skin: "chatgpt" },
        backend: { type: "digigraph" },
      },
    });
    expect(cfg.deployment?.chrome.skin).toBe("chatgpt");
    expect(
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "acme",
          chrome: { skin: "ChatGPT" },
          backend: { type: "digigraph" },
        },
      }).deployment?.chrome.skin,
    ).toBe("chatgpt");
    const ink = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        chrome: { skin: "react-ink" },
        backend: { type: "digigraph" },
      },
    });
    expect(ink.deployment?.chrome.skin).toBe("react-ink");
    expect(() =>
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "x",
          chrome: { skin: "ink" },
          backend: { type: "digigraph" },
        },
      }),
    ).toThrow(/skin/);
  });

  it("accepts a foundry per-turn tool-call cap and rejects a non-cap", () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "x",
        backend: {
          type: "foundry",
          projectEndpoint: "https://example.services.ai.azure.com",
          agentName: "agent",
          maxToolCalls: 5,
        },
      },
    });
    expect(cfg.deployment?.backend).toMatchObject({ type: "foundry", maxToolCalls: 5 });

    const unlimited = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "x",
        backend: {
          type: "foundry",
          projectEndpoint: "https://example.services.ai.azure.com",
          agentName: "agent",
        },
      },
    });
    expect(unlimited.deployment?.backend).not.toHaveProperty("maxToolCalls");

    for (const maxToolCalls of [0, -1, 1.5, 101]) {
      expect(() =>
        parseDigichatConfig({
          version: 1,
          deployment: {
            slug: "x",
            backend: {
              type: "foundry",
              projectEndpoint: "https://example.services.ai.azure.com",
              agentName: "agent",
              maxToolCalls,
            },
          },
        }),
      ).toThrow(/maxToolCalls/);
    }
  });

  it("accepts shared guardrails and rejects a fraction that cannot pause", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "x",
        backend: { type: "digigraph" },
        guardrails: {
          maxToolCallsPerTurn: 5,
          tokensPerMinute: { deployment: 100_000, user: 80_000 },
        },
      },
    });
    expect(cfg.deployment?.guardrails).toEqual({
      maxToolCallsPerTurn: 5,
      tokensPerMinute: { deployment: 100_000, user: 80_000 },
    });
    // digigraph enforces the cap upstream (X-Digi-Max-Tool-Calls reaches digillm's
    // tool loop), so a cap here is no longer a notice-only configuration.
    expect(warn).not.toHaveBeenCalledWith(expect.stringContaining("notice/best-effort"));
    warn.mockRestore();
    expect(() =>
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "x",
          backend: { type: "digigraph" },
          guardrails: { answerAt: 0.95 },
        },
      }),
    ).toThrow(/answerAt must be below pauseAt/);
    expect(() =>
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "x",
          backend: { type: "digigraph" },
          guardrails: { tokensPerMinute: { user: 0 } },
        },
      }),
    ).toThrow(/user/);

    // The per-trial overlay is a private client deployment asset; the
    // foundry-trial fixture carries the same shape with no client data.
    const trialFile = "fixtures/foundry-trial.yaml";
    const trial = materializeDigichatConfig(
      loadYaml(readFileSync(resolve(configDir, trialFile), "utf8")),
      trialFile,
    );
    expect(trial.deployment?.guardrails).toEqual({
      maxToolCallsPerTurn: 20,
      answerAt: 0.7,
      pauseAt: 0.9,
      rateLimit: true,
    });
    expect(trial.deployment?.guardrails?.tokensPerMinute).toBeUndefined();
    expect(deploymentRateLimitEnabled(trial.deployment?.guardrails)).toBe(true);
    expect(trial.deployment?.backend).not.toHaveProperty("maxToolCalls");
  });

  it("refuses a tool cap on a2a and warns on notice/best-effort backends", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    try {
      expect(() =>
        parseDigichatConfig({
          version: 1,
          deployment: {
            slug: "x",
            backend: { type: "a2a", baseUrl: "https://a2a.example.com" },
            guardrails: { maxToolCallsPerTurn: 2 },
          },
        }),
      ).toThrow(/no tool-call hook/);

      for (const backend of [
        { type: "langgraph", apiUrl: "https://lg.example.com", assistantId: "agent" },
        { type: "ag-ui", url: "https://agui.example.com/run" },
      ]) {
        warn.mockClear();
        const cfg = parseDigichatConfig({
          version: 1,
          deployment: { slug: "x", backend, guardrails: { maxToolCallsPerTurn: 2 } },
        });
        expect(cfg.deployment?.guardrails?.maxToolCallsPerTurn).toBe(2);
        expect(warn).toHaveBeenCalledWith(
          expect.stringContaining(`${backend.type} is notice/best-effort`),
        );
      }

      warn.mockClear();
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "x",
          backend: {
            type: "openai-responses",
            baseUrl: "https://api.example.com/v1",
            model: "gpt-5",
            apiKeyEnv: "DIGICHAT_BACKEND_EXAMPLE_KEY",
          },
          guardrails: { maxToolCallsPerTurn: 2 },
        },
      });
      expect(warn).not.toHaveBeenCalled();
    } finally {
      warn.mockRestore();
    }
  });

  it("fails closed on foundry http endpoint", () => {
    expect(() =>
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "x",
          backend: {
            type: "foundry",
            projectEndpoint: "http://example.com",
            agentName: "agent",
          },
        },
      }),
    ).toThrow(/https/);
  });

  it("parses all example YAML files", () => {
    const files = [
      "digithings-ai-embed.yaml",
      "dashboard-modal.yaml",
      "operator-mcp.yaml",
      "local-app.yaml",
      "local-app-memory.yaml",
      "local-cli.yaml",
    ];
    const skinFiles = readdirSync(resolve(examplesDir, "skins"))
      .filter((name) => name.endsWith(".yaml"))
      .map((name) => `skins/${name}`);
    expect(skinFiles.length).toBeGreaterThanOrEqual(11);
    for (const name of [...files, ...skinFiles]) {
      const raw = readFileSync(resolve(examplesDir, name), "utf8");
      const doc = loadYaml(raw);
      const cfg = materializeDigichatConfig(doc, name);
      expect(cfg.version).toBe(1);
      expect(cfg.deployment || (cfg.hosts && Object.keys(cfg.hosts).length > 0)).toBeTruthy();
    }
    // Fixtures stand in for the client deployment assets this tree does not
    // ship, so they must parse under the same rules.
    const fixtureFiles = readdirSync(resolve(configDir, "fixtures")).filter((name) =>
      name.endsWith(".yaml"),
    );
    expect(fixtureFiles.length).toBeGreaterThanOrEqual(3);
    for (const name of fixtureFiles) {
      const raw = readFileSync(resolve(configDir, "fixtures", name), "utf8");
      const cfg = materializeDigichatConfig(loadYaml(raw), `fixtures/${name}`);
      expect(cfg.version).toBe(1);
      expect(cfg.deployment || (cfg.hosts && Object.keys(cfg.hosts).length > 0)).toBeTruthy();
    }
  });

  it("keeps dashboard-modal on the digichat skin without a user file picker", () => {
    const raw = readFileSync(resolve(examplesDir, "dashboard-modal.yaml"), "utf8");
    const cfg = parseDigichatConfig(loadYaml(raw), "dashboard-modal.yaml");
    expect(cfg.deployment?.chrome.skin).toBe("digichat");
    expect(welcomeTitle(cfg.deployment?.chrome.welcome)).toBe("Ask about this page.");
    expect(cfg.deployment?.chrome.mode).toBe("modal");
    expect(cfg.deployment?.features.attachments).toBe(false);
    expect(cfg.deployment?.features.pageContext).toBe("silent");
    expect(cfg.deployment?.gate.requiredPlanTier).toBe("desk");
    expect(cfg.deployment?.gate.showByok).toBe(true);
    expect(cfg.deployment?.gate.llmAccess).toBe("operator");
    expect(cfg.deployment?.models.default).toBe("deepseek/deepseek-v4.1-flash-1017");
    expect(cfg.deployment?.models.available).toEqual([
      "deepseek/deepseek-v4.1-flash-1017",
      "openai/gpt-oss-120b",
      "z-ai/glm-5.3-flash",
    ]);
    expect(cfg.deployment?.models.available.some((id) => id.endsWith(":free"))).toBe(false);
  });

  it("pins product embed YAML to digichat skin + digigraph tool catalog", () => {
    const digithings = materializeDigichatConfig(
      loadYaml(readFileSync(resolve(examplesDir, "digithings-ai-embed.yaml"), "utf8")),
      "digithings-ai-embed.yaml",
    );
    const dt = digithings.hosts?.["digithings.ai"];
    expect(dt?.chrome.skin).toBe("digichat");
    expect(welcomeTitle(dt?.chrome.welcome)).toBe("Ask about digithings");
    expect(dt?.backend).toEqual({
      type: "digigraph",
      digisearchIndex: "digithings_docs",
      vaultPathPrefix: "clients/digithings",
    });
    expect(dt?.tools?.allowUserToggle).toBe(true);
    expect(dt?.tools?.catalog.map((t) => t.id)).toEqual(["digisearch", "digivault"]);
    expect(dt?.tools?.catalog.find((t) => t.id === "digisearch")?.default).toBe(true);
    expect(dt?.tools?.catalog.find((t) => t.id === "digivault")?.default).toBe(true);
    expect(dt?.models.allowPicker).toBe(true);
    expect(dt?.gate.showContextMeter).toBe(true);
    expect(dt?.models.catalog).toBe(true);
    expect(dt?.models.default).toBe("deepseek/deepseek-v4.1-flash-1017");
    expect(dt?.models.available).toContain("deepseek/deepseek-v4.1-flash-1017");
    expect(dt?.models.available).toContain("deepseek/deepseek-v4.1-flash");
    expect(dt?.models.available).toContain("google/gemini-3.5-flash-lite");
    expect(dt?.models.available).toContain("openai/gpt-6-luna");
    expect(dt?.models.available).toContain("qwen/qwen3.8-flash");
    expect(dt?.models.available).toContain("z-ai/glm-5.3-flash");
    expect(dt?.models.available).toContain("z-ai/glm-5.3");
    expect(dt?.models.available).toContain("google/gemini-3.8-flash");
    expect(dt?.models.available).not.toContain("qwen/qwen3.8-max");
    expect(dt?.models.costPerWindow).toEqual({ usd: 0.0125565, windowSeconds: 86400 });
    expect(
      dt?.models.picker?.groups.find((group) => group.premium),
    ).toBeUndefined();
    expect(
      dt?.models.picker?.groups.flatMap((group) =>
        group.models.filter((model) => model.premium).map((model) => model.id),
      ),
    ).toEqual(["google/gemini-3.8-flash", "z-ai/glm-5.3"]);
    expect(dt?.models.picker?.presets.find((preset) => preset.id === "reasoning")?.model).toBe(
      "z-ai/glm-5.3-flash",
    );
    expect(dt?.models.available).not.toContain("openai/gpt-5.6-luna");
    expect(dt?.models.available).not.toContain("google/gemini-3.1-flash-lite");
    expect(dt?.models.available).not.toContain("deepseek/deepseek-v4-pro");
    expect(dt?.models.available).not.toContain("z-ai/glm-4.7-flash");
    expect(dt?.models.available).not.toContain("openai/gpt-5.6-sol");
    expect(dt?.models.available).not.toContain("google/gemini-3.7-flash");
    expect(dt?.models.available.some((id) => id.endsWith(":free"))).toBe(false);
    expect(dt?.models.picker?.presets.map((preset) => preset.id)).toEqual([
      "auto",
      "reasoning",
      "fast",
      "light",
    ]);
    expect(dt?.models.picker?.groups.length).toBeGreaterThan(0);
    expect(dt?.mcp?.allowUserServers).toBe(false);
    expect(dt?.gate.webSearch).toBe(true);
    expect(dt?.gate.showContextMeter).toBe(true);
    expect(dt?.guardrails).toEqual({
      maxToolCallsPerTurn: 20,
      answerAt: 0.7,
      pauseAt: 0.9,
      rateLimit: true,
      tokensPerMinute: { user: 80000 },
    });
    expect(deploymentRateLimitEnabled(dt?.guardrails)).toBe(true);
    expect(dt?.prompt).toContain("Web search is on");
    expect(allowedForceTools(dt)).toEqual(["digisearch", "digivault"]);

    // Client embed overlays are private client deployment assets, so the
    // locked-tenant fixture carries the shape this tree no longer ships.
    const locked = materializeDigichatConfig(
      loadYaml(readFileSync(resolve(configDir, "fixtures", "locked-tenant.yaml"), "utf8")),
      "fixtures/locked-tenant.yaml",
    );
    const lockedHost = locked.hosts?.["locked.test"];
    expect(lockedHost?.chrome.skin).toBe("digichat");
    expect(lockedHost?.backend.type).toBe("digigraph");
    expect(lockedHost?.guardrails).toEqual({
      maxToolCallsPerTurn: 20,
      answerAt: 0.7,
      pauseAt: 0.9,
      rateLimit: false,
    });
    expect(deploymentRateLimitEnabled(lockedHost?.guardrails)).toBe(false);
    // backend.digisearchIndex was retired; Help search reaches the model only as
    // the digisearch MCP server, whose setup names the help index.
    expect(lockedHost?.tools?.catalog).toEqual([]);
    const lockedServers = lockedHost?.mcp?.servers ?? [];
    expect(lockedServers.find((s) => s.id === "digisearch")?.setup?.index_name).toBe(
      "locked_tenant_help",
    );
    expect(lockedServers.find((s) => s.id === "digisearch")?.allowedTools).toEqual([
      "semantic",
      "web_search",
    ]);
    expect(lockedServers.find((s) => s.id === "digivault")?.allowedTools).toEqual([
      "search_notes",
      "search_tag",
      "backlinks",
    ]);
    expect(lockedHost?.gate?.webSearch).toBe(false);
    expect(lockedHost?.gate?.showContextMeter).toBeUndefined();
    expect(lockedHost?.gate?.lockSessionControls).toBe(true);
    expect(lockedHost?.features.modelPicker).toBe(true);
    expect(lockedHost?.models.catalog).toBe(true);
    expect(lockedHost?.models.allowPicker).toBe(true);
    expect(lockedHost?.models.picker?.presets[0]?.id).toBe("auto");
    expect(lockedHost?.models.costPerWindow).toBeUndefined();
    expect(lockedHost?.models.available).toContain("z-ai/glm-5.3");
    expect(lockedHost?.models.available).toContain("google/gemini-3.8-flash");
    expect(lockedHost?.guardrails?.tokensPerMinute).toBeUndefined();
    expect(lockedHost?.models.picker?.presets.find((preset) => preset.id === "reasoning")?.model).toBe(
      "z-ai/glm-5.3-flash",
    );
    expect(lockedHost?.chrome.theme).toBe("light");
    expect(lockedHost?.mcp?.allowUserServers).toBe(false);
    expect(lockedHost?.mcp?.servers.map((s) => s.id)).toEqual(["helpdesk", "digisearch", "digivault"]);
    expect(lockedHost?.mcp?.servers[0]?.tokenEnv).toBe("HELPDESK_API_TOKEN");
    expect(lockedHost?.mcp?.servers[0]?.authHeader).toBe("Authorization");
    expect(allowedForceTools(lockedHost)).toEqual(["helpdesk", "digisearch", "digivault"]);
  });

  it("keeps the tenantb picker locked only when tenantbPicker is false", () => {
    const locked = parseDigichatConfig({
      version: 1,
      hosts: {
        "tenantb.example.com": {
          slug: "tenantb",
          backend: { type: "digigraph" },
          features: { modelPicker: true },
          gate: { lockSessionControls: true },
          models: {
            catalog: true,
            tenantbPicker: false,
            priceCapUsdPerMillion: 2,
            costPerWindow: { usd: 0.0125565 },
          },
        },
      },
    });
    const host = locked.hosts?.["tenantb.example.com"];
    expect(host?.models.available).toEqual([]);
    expect(host?.models.allowPicker).toBe(false);
    expect(host?.models.picker).toBeUndefined();
    expect(host?.models.default).toBeUndefined();
    expect(host?.features.modelPicker).toBe(false);
    expect(host?.gate.lockSessionControls).toBe(true);
    // tenantb never carries a premium meter, locked or open (2.6.8).
    expect(host?.models.costPerWindow).toBeUndefined();

    const open = parseDigichatConfig({
      version: 1,
      hosts: {
        "tenantb.example.com": {
          slug: "tenantb",
          backend: { type: "digigraph" },
          models: {
            catalog: true,
            tenantbPicker: true,
            priceCapUsdPerMillion: 2,
            costPerWindow: { usd: 0.0125565 },
          },
        },
      },
    });
    const opened = open.hosts?.["tenantb.example.com"];
    expect(opened?.features.modelPicker).toBe(true);
    expect(opened?.models.available).toContain("z-ai/glm-5.3");
    expect(opened?.models.picker?.presets.find((preset) => preset.id === "reasoning")?.model).toBe(
      "z-ai/glm-5.3-flash",
    );
    // tenantb carries no premium meter, even when a row writes one (2.6.8).
    expect(opened?.models.costPerWindow).toBeUndefined();
  });

  it("parses operator MCP servers on the example config without leaking URLs", () => {
    const cfg = parseDigichatConfig(
      loadYaml(readFileSync(resolve(examplesDir, "operator-mcp.yaml"), "utf8")),
      "operator-mcp.yaml",
    );
    const dep = cfg.deployment;
    expect(dep?.mcp?.servers.map((s) => s.id)).toEqual(["operator"]);
    expect(dep?.mcp?.allowUserServers).toBe(false);
    expect(allowedForceTools(dep)).toEqual(["digisearch", "digivault", "operator"]);
  });

  it("denies web search on the operator-MCP example while keeping docs + MCP tools", () => {
    const cfg = parseDigichatConfig(
      loadYaml(readFileSync(resolve(examplesDir, "operator-mcp.yaml"), "utf8")),
      "operator-mcp.yaml",
    );
    const dep = cfg.deployment;
    expect(dep?.gate?.webSearch).toBe(false);
    expect(dep?.tools?.catalog.some((t) => t.id === "web_search")).toBe(false);
  });

  it("ships a complete YAML install for every catalog template id", () => {
    const skinDir = resolve(examplesDir, "skins");
    for (const id of THREAD_SKINS) {
      const raw = readFileSync(resolve(skinDir, `${id}.yaml`), "utf8");
      const cfg = parseDigichatConfig(loadYaml(raw), id);
      expect(cfg.deployment?.chrome.skin).toBe(id);
      expect(cfg.deployment?.auth).toBe("anonymous");
      expect(cfg.deployment?.backend.type).toBe("digigraph");
      if (id === "digichat") {
        expect(cfg.deployment?.chrome.transcript.userAlign).toBe("left");
        expect(cfg.deployment?.chrome.theme).toBe("dark");
        expect(welcomeTitle(cfg.deployment?.chrome.welcome)).toBe("Ask a question");
        expect(cfg.deployment?.tools?.catalog ?? []).toEqual([]);
        expect(cfg.deployment?.features.attachments).toBe(true);
      }
    }
  });
});

describe("disclosure helpers", () => {
  it("maps visibility / defaultOpen / locked", () => {
    expect(disclosureIsVisible("off")).toBe(false);
    expect(disclosureIsVisible("collapsed")).toBe(true);
    expect(disclosureDefaultOpen("collapsed")).toBe(false);
    expect(disclosureDefaultOpen("expanded")).toBe(true);
    expect(disclosureDefaultOpen("locked_open")).toBe(true);
    expect(disclosureIsLocked("locked_open")).toBe(true);
    expect(disclosureIsLocked("expanded")).toBe(false);
  });
});

describe("McpServerSchema operator-static auth (#3841)", () => {
  it("accepts token/tokenEnv/authHeader on an operator MCP server", () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        mcp: {
          servers: [
            {
              id: "tenanta",
              url: "https://mcp.tenanta.example/mcp",
              tokenEnv: "tenanta_MCP_TOKEN",
              authHeader: "X-API-Key",
            },
          ],
        },
      },
    });
    const server = cfg.deployment?.mcp?.servers?.[0];
    expect(server?.tokenEnv).toBe("tenanta_MCP_TOKEN");
    expect(server?.authHeader).toBe("X-API-Key");
    expect(server?.token).toBeUndefined();
  });

  it("rejects a malformed authHeader value", () => {
    expect(() =>
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "acme",
          backend: { type: "digigraph" },
          mcp: {
            servers: [
              {
                id: "tenanta",
                url: "https://mcp.tenanta.example/mcp",
                authHeader: "bad header!",
              },
            ],
          },
        },
      }),
    ).toThrow();
  });
});

describe("McpServerSchema operator tool allowlist (REF-284)", () => {
  it("parses an MCP server with allowedTools and mutatingTools", () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        mcp: {
          servers: [
            {
              id: "atlassian",
              url: "https://mcp.atlassian.com/v1/sse",
              allowedTools: ["addOrEditJiraIssueComment"],
              mutatingTools: ["addOrEditJiraIssueComment"],
            },
          ],
        },
      },
    });
    const server = cfg.deployment?.mcp?.servers?.[0];
    expect(server?.allowedTools).toEqual(["addOrEditJiraIssueComment"]);
    expect(server?.mutatingTools).toEqual(["addOrEditJiraIssueComment"]);
  });

  it("parses an allowlist as large as the widest real read-scope surface", () => {
    // digiquant's `scope="read"` server advertises 113 tools
    // (`READ_SCOPE_TOOLS` in digiquant/src/digiquant/mcp_server.py) and
    // `config/examples/dashboard-modal.yaml` is that row. So the entry bound
    // has to clear 113 with headroom — an allowlist the operator cannot
    // express is the silent whole-config parse failure this leaf removes, now
    // self-inflicted by a bound too small to hold our own corpus.
    const readScope = Array.from(
      { length: 113 },
      (_, i) => `digifetch_read_${String(i).padStart(3, "0")}`,
    );
    expect(readScope).toHaveLength(113);
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        mcp: {
          servers: [
            {
              id: "digiquant",
              url: "https://mcp.digithings.ai/mcp",
              allowedTools: readScope,
            },
          ],
        },
      },
    });
    expect(cfg.deployment?.mcp?.servers?.[0]?.allowedTools).toHaveLength(113);
  });

  it("parses the longest tool name in the widest real read-scope surface", () => {
    // `dashboard_get_policy_gate_evaluation` is the longest name in digiquant's
    // `READ_SCOPE_TOOLS` — the same 113-tool surface as the test above. It ties
    // `MAX_MCP_TOOL_NAME_LENGTH` to our corpus rather than to a synthetic string:
    // a name bound that the widest row we actually ship has already cleared is a
    // bound we know something about.
    //
    // The literal 36 is asserted rather than imported. This file deliberately
    // does not import the bounds from `./mcp-servers`: a bound the test reads
    // out of the code moves when the code moves, and then pins nothing.
    const longest = "dashboard_get_policy_gate_evaluation";
    expect(longest).toHaveLength(36);
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        mcp: {
          servers: [
            {
              id: "digiquant",
              url: "https://mcp.digithings.ai/mcp",
              allowedTools: [longest],
              mutatingTools: [longest],
            },
          ],
        },
      },
    });
    expect(cfg.deployment?.mcp?.servers?.[0]?.allowedTools).toEqual([longest]);
    expect(cfg.deployment?.mcp?.servers?.[0]?.mutatingTools).toEqual([longest]);
  });

  it("rejects an allowlist one entry over the bound, on either key", () => {
    // The other side of the 113-entry bound above (review #5061 round 2, S1).
    // Nothing pinned that these bounds reject: until now only the accepting side
    // was tested, so a bound that had quietly stopped rejecting would have gone
    // green. What that would hide is the expensive failure — an over-budget row
    // truncated to its first 256 entries, i.e. an allowlist that silently lost
    // tools, or a parse failure that takes the row's other servers with it.
    const overBudget = Array.from({ length: 257 }, (_, i) => `digifetch_read_${i}`);
    const parseWith = (allowedTools: string[], mutatingTools?: string[]) => ({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        mcp: {
          servers: [
            {
              id: "digiquant",
              url: "https://mcp.digithings.ai/mcp",
              allowedTools,
              mutatingTools,
            },
          ],
        },
      },
    });
    expect(() => parseDigichatConfig(parseWith(overBudget))).toThrow();
    expect(() => parseDigichatConfig(parseWith(["search_tickets"], overBudget))).toThrow();
  });

  it("rejects a tool name one character over the name bound", () => {
    // Same two-sided argument for the name bound. 64 is the width of digigraph's
    // `prefixed_tool_name` truncation, so the 65th character is a name digigraph
    // cannot carry unambiguously — the whole reason the bound is where it is.
    const nameOf = (length: number) => "t".repeat(length);
    const parseWith = (allowedTools: string[]) => ({
      version: 1,
      deployment: {
        slug: "acme",
        backend: { type: "digigraph" },
        mcp: {
          servers: [
            {
              id: "atlassian",
              url: "https://mcp.atlassian.com/v1/sse",
              allowedTools,
            },
          ],
        },
      },
    });
    const atBound = parseDigichatConfig(parseWith([nameOf(64)]));
    expect(atBound.deployment?.mcp?.servers?.[0]?.allowedTools).toEqual([nameOf(64)]);
    expect(() => parseDigichatConfig(parseWith([nameOf(65)]))).toThrow();
  });

  it("still rejects an unknown key on an MCP server", () => {
    // The allowlist fields must not have loosened McpServerSchema from
    // `.strict()`. A typo'd key is still a hard parse failure rather than a
    // silently ignored field.
    expect(() =>
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "acme",
          backend: { type: "digigraph" },
          mcp: {
            servers: [
              {
                id: "atlassian",
                url: "https://mcp.atlassian.com/v1/sse",
                allowdTools: ["addOrEditJiraIssueComment"],
              },
            ],
          },
        },
      }),
    ).toThrow();
  });
});

describe("allowlistModelId", () => {
  it("passes through when available is empty", () => {
    expect(allowlistModelId(undefined, "any-model")).toBe("any-model");
    expect(allowlistModelId({ available: [] }, undefined)).toBeUndefined();
    expect(allowlistModelId({ available: [], default: "d" }, undefined)).toBe("d");
  });

  it("fail-closes when available is non-empty", () => {
    const models = {
      default: "a",
      available: ["a", "b"],
    };
    expect(allowlistModelId(models, "b")).toBe("b");
    expect(allowlistModelId(models, "c")).toBeUndefined();
    expect(allowlistModelId(models, undefined)).toBe("a");
  });
});

describe("preset selection on the BFF", () => {
  const models = {
    default: "m/auto",
    available: ["m/auto", "m/reason", "m/light"],
    picker: {
      showFullList: true,
      groups: [],
      presets: [
        { id: "auto", label: "Auto", description: "", model: "m/auto" },
        { id: "reasoning", label: "Reasoning", description: "", model: "m/reason" },
        { id: "fast", label: "Fast", description: "", model: "m/off-list" },
        { id: "router", label: "Router", description: "", model: "openrouter/auto" },
      ],
    },
  };

  it("maps a preset token onto its model and re-checks the allowlist", () => {
    expect(resolveHouseModelSelection(models, "preset:reasoning")).toBe("m/reason");
    expect(resolveHouseModelSelection(models, " preset:auto ")).toBe("m/auto");
    // A preset whose model is not on the list is refused, not forwarded.
    expect(resolveHouseModelSelection(models, "preset:fast")).toBeUndefined();
    expect(resolveHouseModelSelection(models, "preset:nope")).toBeUndefined();
    expect(resolveHouseModelSelection(models, "preset:")).toBeUndefined();
  });

  it("keeps raw ids on the allowlist and refuses the rest", () => {
    expect(resolveHouseModelSelection(models, "m/light")).toBe("m/light");
    expect(resolveHouseModelSelection(models, "openai/gpt-5.6-sol")).toBeUndefined();
    expect(resolveHouseModelSelection(models, undefined)).toBe("m/auto");
  });

  it("builds the router list only for the router pick, never including the router", () => {
    expect(routerModelsHeader(models, "m/auto")).toBeUndefined();
    expect(routerModelsHeader(models, undefined)).toBeUndefined();
    const withRouter = { ...models, available: [...models.available, "openrouter/auto"] };
    expect(routerModelsHeader(withRouter, "openrouter/auto")).toBe("m/auto,m/reason,m/light");
    const withPremium = {
      ...withRouter,
      available: [...withRouter.available, "z-ai/glm-5.3"],
      picker: {
        ...withRouter.picker,
        groups: [
          {
            provider: "Premium",
            premium: true,
            models: [{ id: "z-ai/glm-5.3", label: "GLM 5.3" }],
          },
        ],
      },
    };
    expect(routerModelsHeader(withPremium, "openrouter/auto")).toBe("m/auto,m/reason,m/light");
    expect(premiumModelsHeader(withPremium)).toBe("z-ai/glm-5.3");
    const noRouterPreset = { ...models, picker: { ...models.picker, presets: [] } };
    expect(routerModelsHeader(noRouterPreset, "openrouter/auto")).toBeUndefined();
  });

  it("lets the catalog win over a hand list instead of failing the config", () => {
    const raw = loadYaml(
      readFileSync(resolve(examplesDir, "../defaults.yaml"), "utf8"),
    ) as { hosts: Record<string, { models: Record<string, unknown> }> };
    const host = Object.keys(raw.hosts)[0]!;
    raw.hosts[host]!.models.available = ["openai/gpt-5.6-sol"];
    const parsed = parseDigichatConfig(raw, "mixed.yaml");
    const available = parsed.hosts?.[host]?.models.available ?? [];
    expect(available).not.toContain("openai/gpt-5.6-sol");
    expect(available).toContain("deepseek/deepseek-v4.1-flash-1017");
  });
});

describe("GateSchema searchEngine (#4724)", () => {
  it("accepts an allowlisted engine name", () => {
    expect(GateSchema.parse({ searchEngine: "exa" }).searchEngine).toBe("exa");
  });

  it("omits searchEngine when unset (auto by omission)", () => {
    expect(GateSchema.parse({}).searchEngine).toBeUndefined();
  });

  it("rejects an unknown engine name", () => {
    expect(() => GateSchema.parse({ searchEngine: "not-an-engine" })).toThrow();
  });
});

describe("schema_version: the document format marker (one-config S1)", () => {
  const doc = () => ({
    version: 1,
    deployment: { slug: "acme", backend: { type: "digigraph" as const } },
  });

  it("keeps a document without the marker exactly as before", () => {
    const cfg = parseDigichatConfig(doc());
    expect(cfg.schema_version).toBeUndefined();
    expect(cfg.version).toBe(1);
  });

  it("accepts schema_version: 2; the marker is additive", () => {
    const cfg = parseDigichatConfig({ ...doc(), schema_version: 2 });
    expect(cfg.schema_version).toBe(2);
    expect(cfg.deployment).toEqual(parseDigichatConfig(doc()).deployment);
  });

  it("migrates an explicit v1 marker forward — identity, content unchanged", () => {
    const cfg = parseDigichatConfig({ ...doc(), schema_version: 1 });
    expect(cfg.schema_version).toBe(2);
    expect(cfg.deployment).toEqual(parseDigichatConfig(doc()).deployment);
  });

  it("fails closed on an unknown marker, naming the source", () => {
    for (const schema_version of [3, 0, 1.5, "2", null]) {
      expect(() =>
        parseDigichatConfig({ ...doc(), schema_version }, "house.yaml"),
      ).toThrow(
        /house\.yaml: unsupported schema_version .* — expected 1 or 2, or omit the field for a legacy v1 document/,
      );
    }
  });

  it("rejects the marker nested in a deployment row (the marker is top-level only)", () => {
    expect(() =>
      parseDigichatConfig({
        version: 1,
        deployment: { slug: "acme", backend: { type: "digigraph" }, schema_version: 2 },
      }),
    ).toThrow(/schema_version/);
  });
});

/**
 * Per-trial Foundry agent routing (DigiChat 2.7.1).
 *
 * One shared container serves many trials: the URL carries a 32-hex trial id
 * and the Foundry agent name is rendered from `agentNameTemplate`. The config
 * shape is additive — an `agentName`-only document parses exactly as before.
 */
describe("Foundry per-trial agent routing (DigiChat 2.7.1)", () => {
  const PROJECT_ENDPOINT =
    "https://dg-agentic-trials-shared.services.ai.azure.com/api/projects/datatap-trial-chat";
  const sharedConfig = resolve(__dirname, "../../../config/datatap-trial-shared.yaml");

  function doc(agent: Record<string, unknown>) {
    return {
      version: 1,
      deployment: {
        slug: "trial",
        backend: {
          type: "foundry",
          projectEndpoint: PROJECT_ENDPOINT,
          ...agent,
        },
      },
    };
  }

  it("parses a template-only backend and leaves agentName-only configs unchanged", () => {
    const templated = parseDigichatConfig(doc({ agentNameTemplate: "trial-{trialId}" }));
    expect(templated.deployment?.backend).toEqual({
      type: "foundry",
      projectEndpoint: PROJECT_ENDPOINT,
      agentNameTemplate: "trial-{trialId}",
    });
    expect(templated.deployment?.backend).not.toHaveProperty("agentName");

    const named = parseDigichatConfig(doc({ agentName: "digichat" }));
    expect(named.deployment?.backend).toMatchObject({
      type: "foundry",
      agentName: "digichat",
    });
    expect(named.deployment?.backend).not.toHaveProperty("agentNameTemplate");
  });

  it("requires exactly one of agentName and agentNameTemplate", () => {
    expect(() => parseDigichatConfig(doc({}))).toThrow(/agentName/);
    expect(() =>
      parseDigichatConfig(doc({ agentName: "a", agentNameTemplate: "trial-{trialId}" })),
    ).toThrow(/exactly one/);
  });

  it("requires the literal {trialId} placeholder in the template", () => {
    expect(() => parseDigichatConfig(doc({ agentNameTemplate: "trial-agent" }))).toThrow(
      /\{trialId\}/,
    );
  });

  it("refuses a REPLACE- placeholder in the template", () => {
    expect(() =>
      parseDigichatConfig(doc({ agentNameTemplate: "trial-REPLACE-AGENT-{trialId}" })),
    ).toThrow(/REPLACE-/);
  });

  it("loads and validates config/datatap-trial-shared.yaml", () => {
    const cfg = loadDigichatConfig({ fileContents: readFileSync(sharedConfig, "utf8"), env: {} });
    expect(cfg.deployment?.backend).toEqual({
      type: "foundry",
      projectEndpoint: PROJECT_ENDPOINT,
      agentNameTemplate: "trial-{trialId}",
    });
    expect(cfg.deployment?.chrome.accent).toEqual({
      color: "#b5562b",
      foreground: "#ffffff",
    });
    expect(cfg.deployment?.chrome.mode).toBe("app");
    // The DataTap status bar names the backend, so the trial configures no
    // labels of its own; the meter is opted in and no digichat credit renders.
    expect(cfg.deployment?.chrome.agentLabel).toBeUndefined();
    expect(cfg.deployment?.chrome.providerLabel).toBeUndefined();
    expect(cfg.deployment?.chrome.attribution).toBe(false);
    expect(cfg.deployment?.gate.showContextMeter).toBe(true);
    // A single-purpose trial container: no host registry, so host resolution
    // is never part of the trial path.
    expect(cfg.hosts).toBeUndefined();
  });
});
