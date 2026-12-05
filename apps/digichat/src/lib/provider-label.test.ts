import { describe, expect, it } from "vitest";
import { BACKEND_ADAPTERS } from "./backend-adapters";
import type { BYOKProvider } from "./byok-providers";
import { HOUSE_BACKEND_ID, agentSlotLabel, backendLabel } from "./provider-label";

describe("backendLabel (#4597)", () => {
  it("names the own-key provider when the session carries one", () => {
    expect(backendLabel("openrouter")).toBe("openrouter");
    expect(backendLabel("anthropic")).toBe("anthropic");
  });

  it("falls back to the house backend when no own key is set", () => {
    expect(backendLabel(null)).toBe(HOUSE_BACKEND_ID);
    expect(backendLabel(undefined)).toBe(HOUSE_BACKEND_ID);
  });

  it("never names a blank provider", () => {
    expect(backendLabel("" as BYOKProvider)).toBe(HOUSE_BACKEND_ID);
    expect(backendLabel("  " as BYOKProvider)).toBe(HOUSE_BACKEND_ID);
  });

  // REF-4879. A Foundry tenant is answered by its own agent, not by the
  // house model provider: naming the house backend there would be a lie
  // (ARCHITECTURE.md, "The composer provider chip names the backend that
  // serves the chat"). This branch arrived with #6073 and no test read it,
  // so it could be deleted with the whole suite green.
  it("names the Foundry backend when the session runs on one", () => {
    expect(backendLabel(null, "foundry")).toBe("foundry");
    expect(backendLabel(undefined, "foundry")).toBe("foundry");
  });

  // The branch is narrow on purpose: a Foundry tenant is answered by its
  // own agent, every other backend is the house one, and a session that
  // carries its own key names that key. A branch that answered every
  // backend with the Foundry name would name a lie on every other tenant.
  it("names the Foundry backend only when the session runs on one", () => {
    // Every backend type the app supports, from the registry that holds
    // one adapter per type. The registry's key set is pinned against the
    // BackendType union by `backend-adapters.test.ts`, so a new backend
    // type cannot fall behind this case.
    const types = Object.keys(BACKEND_ADAPTERS);
    expect(types).toContain("foundry");
    for (const type of types) {
      if (type === "foundry") continue;
      expect(backendLabel(null, type)).toBe(HOUSE_BACKEND_ID);
      expect(backendLabel(undefined, type)).toBe(HOUSE_BACKEND_ID);
    }
    // No backend type at all is the house backend too.
    expect(backendLabel(null, undefined)).toBe(HOUSE_BACKEND_ID);
    // The own key still wins over the serving backend.
    expect(backendLabel("openrouter", "foundry")).toBe("openrouter");
    // A blank own key is no own key.
    expect(backendLabel("" as BYOKProvider, "foundry")).toBe("foundry");
  });
});

describe("configured labels (synthetic-oem chat surface)", () => {
  it("keeps the backend string when a tenant label is set; a label may not rename it", () => {
    expect(backendLabel(null, "foundry", "azure-openai")).toBe("foundry");
    expect(backendLabel(null, "digigraph", "azure-openai")).toBe(HOUSE_BACKEND_ID);
  });

  it("hides the provider when the tenant configured an empty label", () => {
    expect(backendLabel(null, "foundry", "")).toBe("");
    expect(backendLabel(null, "foundry", "   ")).toBe("");
  });

  it("still names the own key over a hide-or-ignore configured label", () => {
    expect(backendLabel("openrouter", "foundry", "azure-openai")).toBe("openrouter");
    expect(backendLabel("openrouter", "foundry", "")).toBe("openrouter");
  });

  it("names a Foundry chat's agent by its own name, and nobody else", () => {
    expect(agentSlotLabel("foundry", undefined, "digichat-dev")).toBe("digichat-dev");
    expect(agentSlotLabel("digigraph", undefined, "digichat-dev")).toBeUndefined();
    expect(agentSlotLabel(undefined, "x", "digichat-dev")).toBeUndefined();
  });

  it("shows no agent slot until the agent's name is known", () => {
    expect(agentSlotLabel("foundry")).toBeUndefined();
    expect(agentSlotLabel("foundry", undefined, "  ")).toBeUndefined();
  });

  it("keeps the agent's own name when a tenant label is set; empty hides the slot", () => {
    expect(agentSlotLabel("foundry", "synthetic-oem-docs", "digichat-dev")).toBe("digichat-dev");
    expect(agentSlotLabel("foundry", "", "digichat-dev")).toBe("");
  });

  it("prints the backend value unchanged, including a name with a space and a capital", () => {
    expect(backendLabel(null, "foundry", "Azure OpenAI")).toBe("foundry");
    expect(agentSlotLabel("foundry", "synthetic-oem Docs", "DigiChat Dev")).toBe("DigiChat Dev");
  });
});
