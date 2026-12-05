/**
 * `/t/[trialId]` validation and theming (DigiChat 2.7.1).
 *
 * The page is the trust boundary for the trial id: only 32 lowercase hex
 * characters may reach the chat client, and the page always renders from the
 * primary deployment's chrome (accent included), never from the request host.
 */
import { isValidElement, type ReactElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new Error("NEXT_NOT_FOUND");
  },
}));

// The page's only client component (it owns the readiness gate and mounts the
// chat once ready). Stubbed so this test covers the page's own validation and
// config resolution, not the chat shell's module graph.
vi.mock("./trial-landing", () => ({
  TrialLanding: function TrialLanding() {
    return null;
  },
}));

const { default: TrialPage, generateMetadata } = await import("./page");

import {
  resetDigichatConfigForTests,
  setDigichatConfigForTests,
} from "@/lib/deploy-config/loader";
import { parseDigichatConfig } from "@/lib/deploy-config/schema";

const TRIAL_ID = "0123456789abcdef0123456789abcdef";

function trialConfig(backend: Record<string, unknown> = {}) {
  return parseDigichatConfig({
    version: 1,
    deployment: {
      slug: "trial",
      chrome: {
        mode: "app",
        accent: { color: "#b5562b", foreground: "#fff7f2" },
      },
      backend: {
        type: "foundry",
        projectEndpoint:
          "https://dg-agentic-trials-shared.services.ai.azure.com/projects/synthetic-oem-trial-chat",
        agentNameTemplate: "trial-{trialId}",
        ...backend,
      },
    },
  });
}

async function renderPage(trialId: string) {
  return (await TrialPage({ params: Promise.resolve({ trialId }) })) as ReactElement<{
    trialId?: string;
    clientConfig: { chrome: { mode: string; accent?: { color: string; foreground: string } } };
  }>;
}

afterEach(() => {
  resetDigichatConfigForTests();
});

describe("/t/[trialId]", () => {
  it("renders the landing from the primary deployment and passes the trial id", async () => {
    setDigichatConfigForTests(trialConfig());
    const element = await renderPage(TRIAL_ID);

    expect(isValidElement(element)).toBe(true);
    expect(element.props.trialId).toBe(TRIAL_ID);
    // Chrome comes from the deployment config, not from a hard-coded page.
    expect(element.props.clientConfig.chrome.mode).toBe("app");
    expect(element.props.clientConfig.chrome.accent).toEqual({
      color: "#b5562b",
      foreground: "#fff7f2",
    });
  });

  it.each([
    ["", "empty"],
    ["abc", "too short"],
    ["0123456789abcdef0123456789abcde", "31 chars"],
    ["0123456789abcdef0123456789abcdef0", "33 chars"],
    ["0123456789ABCDEF0123456789ABCDEF", "uppercase"],
    ["0123456789abcdef0123456789abcdeg", "non-hex"],
    ["../../etc/passwd", "path traversal"],
  ])("404s on %s (%s)", async (trialId) => {
    setDigichatConfigForTests(trialConfig());
    await expect(renderPage(trialId)).rejects.toThrow("NEXT_NOT_FOUND");
  });

  it("renders without any embed host: the trial path is host-independent", async () => {
    const cfg = trialConfig();
    expect(cfg.hosts).toBeUndefined();
    setDigichatConfigForTests(cfg);
    const element = await renderPage(TRIAL_ID);
    expect(element.props.trialId).toBe(TRIAL_ID);
  });

  it("titles the tab from the deployment's chrome.title", async () => {
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "trial",
          chrome: { mode: "app", title: "synthetic-oem trial" },
          backend: {
            type: "foundry",
            projectEndpoint:
              "https://dg-agentic-trials-shared.services.ai.azure.com/api/projects/synthetic-oem-trial-chat",
            agentNameTemplate: "trial-{trialId}",
          },
        },
      }),
    );
    const metadata = await generateMetadata();
    expect(metadata.title).toBe("synthetic-oem trial");
  });

  it("falls back to the neutral 'digichat trial' title when chrome.title is unset", async () => {
    setDigichatConfigForTests(trialConfig());
    const metadata = await generateMetadata();
    expect(metadata.title).toBe("digichat trial");
  });
});
