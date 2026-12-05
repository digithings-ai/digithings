import { resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const readAgentSurface = vi.fn();
vi.mock("@/lib/adapters/foundry/agent-surface", () => ({
  readAgentSurface: (target: unknown) => readAgentSurface(target),
}));

import { GET } from "./route";
import { resetEmbedTenantRegistryForTests } from "@/lib/embed-tenants";
import { resetDigichatConfigForTests } from "@/lib/deploy-config/loader";
import { TRIAL_TOKEN_HEADER, setTrialReadinessClientForTests } from "@/lib/trial-gate";
import { createFixtureReadinessClient, type FixtureOutcome } from "@/lib/trial-readiness";

const TRIAL_CONFIG = resolve(__dirname, "../../../../config/fixtures/synthetic-oem-trial.yaml");
const TRIALS_PROJECT =
  "https://dg-agentic-trials-shared.services.ai.azure.com/api/projects/synthetic-oem-trial-chat";
const WEBSITE_PROJECT =
  "https://dg-agentic-synthetic-oem.services.ai.azure.com/api/projects/synthetic-oem-digichat";
const TRIAL_ID = "b8a589749b7d462fac20d17242be2db7";

const REGISTRY = JSON.stringify({
  "dev.synthetic-oem.stream": {
    slug: "synthetic-oem-dev",
    backend: { type: "foundry", projectEndpoint: WEBSITE_PROJECT, agentName: "digichat-dev" },
    gateMode: "trial_form",
    attribution: false,
    token: "website-token",
  },
  "digigraph.example.com": {
    slug: "example",
    backend: { type: "digigraph" },
    gateMode: "ungated",
    token: "example-token",
  },
});

const SURFACE = {
  agent: "digichat-dev",
  model: "gpt-5-mini",
  tools: [{ kind: "azure_ai_search", label: "azure_ai_search" }],
  mcp: [],
};

const TRIAL_TOKEN = "trial-access-token";

function useReadiness(state: FixtureOutcome) {
  setTrialReadinessClientForTests(
    createFixtureReadinessClient({ [TRIAL_ID]: { token: TRIAL_TOKEN, states: [state] } }),
  );
}

const trialRequest = (headers: Record<string, string> = { [TRIAL_TOKEN_HEADER]: TRIAL_TOKEN }) =>
  new Request(`http://127.0.0.1/api/agent-surface?trialId=${TRIAL_ID}`, { headers });

const embedRequest = (headers: Record<string, string>) =>
  new Request("http://127.0.0.1/api/agent-surface", { headers });

beforeEach(() => {
  vi.stubEnv("DIGICHAT_EMBED_TENANTS", REGISTRY);
  vi.stubEnv("DIGICHAT_CONFIG_PATH", TRIAL_CONFIG);
  resetEmbedTenantRegistryForTests();
  resetDigichatConfigForTests();
  readAgentSurface.mockReset();
  readAgentSurface.mockResolvedValue(SURFACE);
  useReadiness("ready");
});

afterEach(() => {
  setTrialReadinessClientForTests(null);
  vi.unstubAllEnvs();
  resetEmbedTenantRegistryForTests();
  resetDigichatConfigForTests();
});

describe("GET /api/agent-surface", () => {
  it("reads the embed tenant's own agent, named server-side", async () => {
    const res = await GET(
      embedRequest({ "x-embed-host": "https://dev.synthetic-oem.stream", "x-embed-token": "website-token" }),
    );
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(await res.json()).toEqual(SURFACE);
    expect(readAgentSurface).toHaveBeenCalledWith({
      projectEndpoint: WEBSITE_PROJECT,
      agentName: "digichat-dev",
      manifestMcpTools: {},
    });
  });

  it("renders the trial agent from the deployment template", async () => {
    const res = await GET(trialRequest());
    expect(res.status).toBe(200);
    expect(readAgentSurface).toHaveBeenCalledWith({
      projectEndpoint: TRIALS_PROJECT,
      agentName: `trial-${TRIAL_ID}`,
      discoverMcp: true,
      manifestMcpTools: {},
    });
  });

  describe("trial readiness gate", () => {
    it("refuses a trial request with no token like an unknown trial", async () => {
      const res = await GET(trialRequest({}));
      expect(res.status).toBe(404);
      expect(readAgentSurface).not.toHaveBeenCalled();
    });

    it("refuses a wrong token like an unknown trial", async () => {
      const res = await GET(trialRequest({ [TRIAL_TOKEN_HEADER]: "wrong" }));
      expect(res.status).toBe(404);
      expect(readAgentSurface).not.toHaveBeenCalled();
    });

    it.each([
      ["pending_resources", 503],
      ["pending_chat", 503],
      ["unavailable", 503],
      ["retry", 503],
      ["failed", 404],
      ["expired", 404],
    ] as const)("refuses the %s state with a bare %i before any read", async (state, status) => {
      useReadiness(state);
      const res = await GET(trialRequest());
      expect(res.status).toBe(status);
      expect(await res.text()).toBe("");
      expect(readAgentSurface).not.toHaveBeenCalled();
    });

    it("does not gate embed tenants", async () => {
      setTrialReadinessClientForTests(null);
      const res = await GET(
        embedRequest({ "x-embed-host": "https://dev.synthetic-oem.stream", "x-embed-token": "website-token" }),
      );
      expect(res.status).toBe(200);
    });
  });

  it("refuses a malformed trial id before any read", async () => {
    for (const id of ["", "abc", `${TRIAL_ID}x`, TRIAL_ID.toUpperCase(), "../digichat-dev"]) {
      const res = await GET(
        new Request(`http://127.0.0.1/api/agent-surface?trialId=${encodeURIComponent(id)}`),
      );
      expect(res.status).toBe(404);
    }
    expect(readAgentSurface).not.toHaveBeenCalled();
  });

  it("refuses an embed host without its token, and a non-Foundry tenant", async () => {
    const wrong = await GET(
      embedRequest({ "x-embed-host": "https://dev.synthetic-oem.stream", "x-embed-token": "nope" }),
    );
    expect(wrong.status).toBe(404);
    const digigraph = await GET(
      embedRequest({
        "x-embed-host": "https://digigraph.example.com",
        "x-embed-token": "example-token",
      }),
    );
    expect(digigraph.status).toBe(404);
    expect(readAgentSurface).not.toHaveBeenCalled();
  });

  it("fails soft with a bare 503 that names nothing", async () => {
    readAgentSurface.mockResolvedValue(null);
    const res = await GET(
      embedRequest({ "x-embed-host": "https://dev.synthetic-oem.stream", "x-embed-token": "website-token" }),
    );
    expect(res.status).toBe(503);
    const body = await res.text();
    expect(body).toBe("");
  });

  // The agent name is the status bar's agent slot, so it is on the wire by
  // design; the project endpoint and the embed token never are.
  it("never echoes the endpoint or token", async () => {
    const res = await GET(
      embedRequest({ "x-embed-host": "https://dev.synthetic-oem.stream", "x-embed-token": "website-token" }),
    );
    const wire = await res.text();
    for (const secret of ["website-token", WEBSITE_PROJECT, "services.ai.azure.com"]) {
      expect(wire).not.toContain(secret);
    }
  });
});
