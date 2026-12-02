import { describe, expect, it } from "vitest";
import { DEFAULT_CLIENT_CONFIG } from "./deploy-config/client-projection";
import { toStockChatPrefsConfig } from "./route-client-config";

const config = (
  backendType: typeof DEFAULT_CLIENT_CONFIG.backendType,
  overrides: { skin?: "digichat" | "stock"; localCompaction?: boolean } = {},
) => ({
  ...DEFAULT_CLIENT_CONFIG,
  backendType,
  chrome: { ...DEFAULT_CLIENT_CONFIG.chrome, skin: (overrides.skin ?? "digichat") as never },
  features: { ...DEFAULT_CLIENT_CONFIG.features, localCompaction: overrides.localCompaction },
});

describe("local compaction default", () => {
  it("is on by default where the client resends the whole thread", () => {
    for (const type of ["digigraph", "openai-completions", "openai-responses", "anthropic", "google-vertex"] as const) {
      expect(toStockChatPrefsConfig(config(type)).localCompaction, type).toBe(true);
    }
  });

  it("stays off where the backend owns the history, trials included", () => {
    for (const type of ["foundry", "langgraph", "ag-ui", "a2a"] as const) {
      expect(toStockChatPrefsConfig(config(type)).localCompaction, type).toBe(false);
      expect(toStockChatPrefsConfig(config(type, { localCompaction: true })).localCompaction, type).toBe(false);
    }
  });

  it("lets a deployment opt out, and needs the digichat skin", () => {
    expect(toStockChatPrefsConfig(config("digigraph", { localCompaction: false })).localCompaction).toBe(false);
    expect(toStockChatPrefsConfig(config("digigraph", { skin: "stock" })).localCompaction).toBe(false);
  });
});
