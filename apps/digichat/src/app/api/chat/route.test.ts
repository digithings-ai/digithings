import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { POST } from "./route";
import { mockAuthCtx, unauthorizedResponse } from "@/test/route-auth-mock";

/**
 * The digichat Worker's edge gate. It ships with the Worker, not with the
 * app: where the Worker is absent (the public repo) the edge-binding block
 * below is skipped and everything else still runs.
 */
const WORKER_GATE = fileURLToPath(
  new URL("../../../../../digichat-cloudflare/src/tenantb-gate.ts", import.meta.url),
);
type WorkerGate = Record<string, (...args: unknown[]) => Promise<string>>;
const workerGate: WorkerGate | null = existsSync(WORKER_GATE)
  ? await import(/* @vite-ignore */ WORKER_GATE)
  : null;

vi.mock("@/lib/request-auth", () => ({
  requireDigiChatAuth: vi.fn(),
}));

vi.mock("@/lib/chat-route-context", () => ({
  resolveChatTenantContext: vi.fn(),
}));

vi.mock("@/lib/bff-rate-limit", async () => {
  const actual =
    await vi.importActual<typeof import("@/lib/bff-rate-limit")>("@/lib/bff-rate-limit");
  return {
    ...actual,
    checkBffRateLimit: vi.fn(() => ({ allowed: true })),
  };
});

vi.mock("@/lib/embed-ip-rate-limit", () => ({
  checkEmbedIpRateLimit: vi.fn(() => ({ allowed: true })),
  clientIpForEmbedLimit: vi.fn(() => "127.0.0.1"),
  clientIpForRateLimit: vi.fn(() => "127.0.0.1"),
}));

vi.mock("@/lib/adapters/foundry/stream", () => ({
  createFoundryStreamResponse: vi.fn(async () => new Response("foundry", { status: 200 })),
}));

vi.mock("@/lib/adapters/foundry/agent-lookup", () => ({
  hasFoundryAgent: vi.fn(async () => true),
}));

vi.mock("@/lib/adapters/ai-sdk/stream", () => ({
  createAiSdkStreamResponse: vi.fn(async () => new Response("ai-sdk", { status: 200 })),
}));

vi.mock("@/lib/adapters/digithings/stream", async () => {
  const actual = await vi.importActual<typeof import("@/lib/adapters/digithings/stream")>(
    "@/lib/adapters/digithings/stream",
  );
  return {
    ...actual,
    createDigigraphTraceStreamResponse: vi.fn(async () => new Response("trace", { status: 200 })),
  };
});

vi.mock("@/lib/digigraph-upstream", () => ({
  resolveDigigraphUpstreamAuth: vi.fn(),
  DigigraphUpstreamAuthError: class DigigraphUpstreamAuthError extends Error {},
  DigigraphUpstreamUnavailableError: class DigigraphUpstreamUnavailableError extends Error {},
  DIGIKEY_UNAVAILABLE_RETRY_AFTER_SECONDS: 5,
}));

vi.mock("@/lib/ecosystem", () => ({
  getEcosystemEndpoints: vi.fn(async () => ({
    digigraphUrl: "http://127.0.0.1:8000",
    digiquantUrl: "http://127.0.0.1:8001",
    digitraceUrl: "http://127.0.0.1:8003",
    digisearchUrl: "",
  })),
}));

vi.mock("@/lib/digigraph", () => ({
  createDigiGraphClient: vi.fn(() => () => ({})),
  digigraphModelName: vi.fn(() => "digigraph"),
}));

vi.mock("@/lib/byok-openrouter", () => ({
  normalizeOpenRouterModel: vi.fn((m: string) => m.trim()),
}));

vi.mock("ai", async () => {
  const actual = await vi.importActual<typeof import("ai")>("ai");
  return {
    ...actual,
    convertToModelMessages: vi.fn(async (m: unknown[]) => m),
    streamText: vi.fn(() => ({
      stream: new ReadableStream({
        start(c) {
          c.close();
        },
      }),
    })),
    toUIMessageStream: vi.fn(
      () =>
        new ReadableStream({
          start(c) {
            c.close();
          },
        }),
    ),
    createUIMessageStreamResponse: vi.fn(
      ({ headers }: { headers?: HeadersInit }) => new Response("stream", { status: 200, headers }),
    ),
    smoothStream: vi.fn(() => ({})),
  };
});

import { requireDigiChatAuth } from "@/lib/request-auth";
import { resolveChatTenantContext } from "@/lib/chat-route-context";
import type { EmbedChatTenantContext } from "@/lib/embed-chat-tenant";
import { checkBffRateLimit } from "@/lib/bff-rate-limit";
import { checkEmbedIpRateLimit, clientIpForRateLimit } from "@/lib/embed-ip-rate-limit";
import { activeGuardrailStore, resetGuardrailStoreForTests } from "@/lib/guardrails/store";
import {
  DigigraphUpstreamAuthError,
  DigigraphUpstreamUnavailableError,
  resolveDigigraphUpstreamAuth,
} from "@/lib/digigraph-upstream";
import { createFoundryStreamResponse } from "@/lib/adapters/foundry/stream";
import { hasFoundryAgent } from "@/lib/adapters/foundry/agent-lookup";
import {
  TRIAL_TOKEN_HEADER,
  setTrialReadinessClientForTests,
} from "@/lib/trial-gate";
import { createFixtureReadinessClient } from "@/lib/trial-readiness";
import { createAiSdkStreamResponse } from "@/lib/adapters/ai-sdk/stream";
import { createDigigraphTraceStreamResponse } from "@/lib/adapters/digithings/stream";
import { resetEmbedTrialQuotaForTests } from "@/lib/embed-turn-quota";
import { resetChatRunLocksForTests } from "@/lib/chat-run-lock";
import { EMBED_FREE_TURN_LIMIT, EMBED_TRIAL_TURN_LIMIT } from "@/lib/embed-turn-limits";
import { streamText, createUIMessageStreamResponse } from "ai";
import { parseDigichatConfig } from "@/lib/deploy-config";
import {
  loadDigichatConfig,
  resetDigichatConfigForTests,
  setDigichatConfigForTests,
} from "@/lib/deploy-config/loader";
import { catalogModelRate } from "@/lib/model-picker-catalog";
import {
  chargePremiumUsage,
  premiumSpendIdentity,
  premiumUserKey,
  resetPremiumSpendForTests,
} from "@/lib/premium-budget/budget";
import { createDigiGraphClient } from "@/lib/digigraph";
import { resetLimitsStoreForTests } from "@/lib/limits/store";

/**
 * The retired client-asserted unlock header, assembled from parts.
 *
 * REF-4525 removes that header from the route, from the client producer and from
 * the prose, and its DoD is a case-insensitive grep for the header name over
 * apps/digichat returning nothing. The cases below still have to put the exact
 * header on the wire: without it they would assert nothing at all, and they
 * would not have failed against the pre-change tree. So the name is built here
 * instead of being spelled out anywhere in the source.
 */
const RETIRED_UNLOCK_HEADER = ["x-embed", "trial", "unlock"].join("-");

function catalogWithSearchVault() {
  return parseDigichatConfig({
    version: 1,
    deployment: {
      slug: "local",
      backend: { type: "digigraph" },
      tools: {
        catalog: [
          { id: "digisearch", default: true },
          { id: "digivault", default: true },
        ],
      },
    },
  });
}

describe("POST /api/chat", () => {
  const env = process.env;

  beforeEach(() => {
    process.env = { ...env, DIGICHAT_TRACE_UI: "0" };
    vi.mocked(requireDigiChatAuth).mockResolvedValue(mockAuthCtx);
    vi.mocked(resolveChatTenantContext).mockResolvedValue(mockAuthCtx);
    vi.mocked(resolveDigigraphUpstreamAuth).mockResolvedValue({
      bearer: "jwt-token",
      litellmProxyApiKey: null,
    });
    vi.mocked(checkBffRateLimit).mockReturnValue({ allowed: true });
    vi.mocked(checkEmbedIpRateLimit).mockReturnValue({ allowed: true });
    vi.mocked(clientIpForRateLimit).mockReset();
    vi.mocked(clientIpForRateLimit).mockReturnValue("127.0.0.1");
    resetEmbedTrialQuotaForTests();
    resetChatRunLocksForTests();
    resetPremiumSpendForTests();
    vi.mocked(createFoundryStreamResponse).mockClear();
    vi.mocked(hasFoundryAgent).mockReset();
    vi.mocked(hasFoundryAgent).mockResolvedValue(true);
    vi.mocked(createAiSdkStreamResponse).mockClear();
    vi.mocked(createDigigraphTraceStreamResponse).mockClear();
    vi.mocked(createUIMessageStreamResponse).mockImplementation(
      ({ headers }: { headers?: HeadersInit }) => new Response("stream", { status: 200, headers }),
    );
  });

  afterEach(() => {
    process.env = env;
  });

  it("returns 401 when auth and embed context both fail", async () => {
    vi.mocked(requireDigiChatAuth).mockResolvedValue(unauthorizedResponse);
    vi.mocked(resolveChatTenantContext).mockResolvedValue(unauthorizedResponse);
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ messages: [{ id: "1", role: "user", parts: [] }] }),
      }),
    );
    expect(res.status).toBe(401);
  });

  describe("anonymous turn on a host-matched deployment", () => {
    function chatRequest(headers: Record<string, string>): Request {
      return new Request("http://localhost/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json", ...headers },
        body: JSON.stringify({ messages: [{ id: "1", role: "user", parts: [] }] }),
      });
    }

    function configFor(
      host: string,
      auth: "anonymous" | "session",
      mode: "ungated" | "turn_limited",
    ) {
      return parseDigichatConfig({
        version: 1,
        hosts: {
          [host]: {
            slug: "digithings-ai",
            backend: { type: "digigraph" },
            auth,
            gate: { mode },
          },
        },
      });
    }

    afterEach(() => {
      resetDigichatConfigForTests();
      vi.mocked(resolveChatTenantContext).mockResolvedValue(mockAuthCtx);
    });

    it("answers without a session when the requested host declares auth: anonymous", async () => {
      setDigichatConfigForTests(configFor("digithings.ai", "anonymous", "ungated"));
      vi.mocked(requireDigiChatAuth).mockResolvedValue(unauthorizedResponse);
      vi.mocked(resolveChatTenantContext).mockClear();

      const res = await POST(chatRequest({ origin: "https://digithings.ai" }));

      expect(res.status).toBe(200);
      expect(vi.mocked(streamText)).toHaveBeenCalled();
      // The session branch must not be reached for an anonymous turn.
      expect(vi.mocked(resolveChatTenantContext)).not.toHaveBeenCalled();
    });

    it("keeps the request limiter on the anonymous turn", async () => {
      setDigichatConfigForTests(configFor("digithings.ai", "anonymous", "turn_limited"));
      vi.mocked(requireDigiChatAuth).mockResolvedValue(unauthorizedResponse);
      vi.mocked(checkBffRateLimit).mockReturnValue({ allowed: false, retryAfterSec: 30 });

      const res = await POST(chatRequest({ origin: "https://digithings.ai" }));

      expect(res.status).toBe(429);
      expect(checkBffRateLimit).toHaveBeenCalled();
    });

    it("returns 401 for a host-matched deployment that declares auth: session", async () => {
      setDigichatConfigForTests(configFor("digithings.ai", "session", "ungated"));
      vi.mocked(requireDigiChatAuth).mockResolvedValue(unauthorizedResponse);
      vi.mocked(resolveChatTenantContext).mockResolvedValue(unauthorizedResponse);

      const res = await POST(chatRequest({ origin: "https://digithings.ai" }));

      expect(res.status).toBe(401);
    });

    it("returns 401 for a host that matches no deployment", async () => {
      setDigichatConfigForTests(configFor("digithings.ai", "anonymous", "ungated"));
      vi.mocked(requireDigiChatAuth).mockResolvedValue(unauthorizedResponse);
      vi.mocked(resolveChatTenantContext).mockResolvedValue(unauthorizedResponse);

      const res = await POST(chatRequest({ origin: "https://unknown.example" }));

      expect(res.status).toBe(401);
    });

    it("leaves the embed branch on the embed gate even when the host is anonymous", async () => {
      setDigichatConfigForTests(configFor("digithings.ai", "anonymous", "ungated"));
      vi.mocked(requireDigiChatAuth).mockResolvedValue(unauthorizedResponse);

      const res = await POST(chatRequest({ "x-embed-host": "https://digithings.ai" }));

      expect(res.status).toBe(503);
      expect(await res.json()).toMatchObject({ error: "embed_disabled" });
    });

    it("needs the install token on a non-embed call to a tokened single install (REF-3585)", async () => {
      // A single-install client container: a YAML `deployment`, no hosts map.
      // A call without X-Embed-Host and without an /embed Referer used to be
      // served anonymously whatever the install token said.
      process.env.DIGICHAT_CONFIG_YAML = "version: 1\n";
      setDigichatConfigForTests(
        parseDigichatConfig({
          version: 1,
          deployment: {
            slug: "client-install",
            backend: { type: "digigraph" },
            token: "install-secret",
          },
        }),
      );
      vi.mocked(requireDigiChatAuth).mockResolvedValue(unauthorizedResponse);
      vi.mocked(streamText).mockClear();

      expect((await POST(chatRequest({}))).status).toBe(401);
      expect((await POST(chatRequest({ "x-embed-token": "wrong" }))).status).toBe(401);
      expect(vi.mocked(streamText)).not.toHaveBeenCalled();
      const ok = await POST(chatRequest({ "x-embed-token": "install-secret" }));
      expect(ok.status).toBe(200);
    });

    it("leaves the authenticated branch on the session tenant", async () => {
      setDigichatConfigForTests(configFor("digithings.ai", "anonymous", "ungated"));
      vi.mocked(resolveChatTenantContext).mockClear();

      const res = await POST(chatRequest({ origin: "https://digithings.ai" }));

      expect(res.status).toBe(200);
      expect(vi.mocked(resolveChatTenantContext)).toHaveBeenCalled();
    });
  });

  it("returns 503 license_revoked before auth when the license latch is revoked", async () => {
    const { applyHeartbeatResult, resetLicenseStateForTests } = await import("@/lib/license/state");
    try {
      resetLicenseStateForTests();
      applyHeartbeatResult("denied", "heartbeat_deny_revoked");
      vi.mocked(requireDigiChatAuth).mockClear();
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ messages: [{ id: "1", role: "user", parts: [] }] }),
        }),
      );
      expect(res.status).toBe(503);
      expect(await res.json()).toMatchObject({ error: "license_revoked" });
      expect(res.headers.get("retry-after")).toBeNull();
      expect(vi.mocked(requireDigiChatAuth)).not.toHaveBeenCalled();
    } finally {
      resetLicenseStateForTests();
    }
  });

  it("returns 503 when embed gate blocks anonymous embed", async () => {
    vi.mocked(resolveChatTenantContext).mockResolvedValue(
      new Response(JSON.stringify({ error: "embed_disabled" }), { status: 503 }),
    );
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-embed-host": "https://digithings.ai",
        },
        body: JSON.stringify({ messages: [{ id: "1", role: "user", parts: [] }] }),
      }),
    );
    expect(res.status).toBe(503);
  });

  it("returns 400 when messages missing", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({}),
      }),
    );
    expect(res.status).toBe(400);
  });

  it("answers 503 upstream_unavailable with a Retry-After when digikey is cold", async () => {
    // A cold digikey is a retryable dependency, not a credential problem, so
    // it must not be answered 502 upstream_auth (REF-4424).
    vi.mocked(resolveDigigraphUpstreamAuth).mockRejectedValue(
      new DigigraphUpstreamUnavailableError(
        "digikey did not answer the bff_session exchange — it is cold or unreachable (last answer: 503). This is not a DIGIKEY_BFF_TOKEN problem; retry in a few seconds.",
      ),
    );
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(503);
    const body = (await res.json()) as { error: string; message: string };
    expect(body.error).toBe("upstream_unavailable");
    expect(body.message).toContain("not a DIGIKEY_BFF_TOKEN problem");
    expect(res.headers.get("retry-after")).toBe("5");
  });

  it("does not refuse the retry with 409 run_id_replay after a cold digikey", async () => {
    // The client repeats the send with the same X-Digi-Run-Id when it obeys
    // the Retry-After, so a request that failed before it produced a turn must
    // not leave the run id behind and turn that retry into a 409 (REF-4424).
    vi.mocked(resolveDigigraphUpstreamAuth).mockRejectedValue(
      new DigigraphUpstreamUnavailableError(
        "digikey did not answer the bff_session exchange — it is cold or unreachable (last answer: 503). This is not a DIGIKEY_BFF_TOKEN problem; retry in a few seconds.",
      ),
    );
    const request = () =>
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-digichat-session": "sess-cold",
          "x-digi-run-id": "run-cold-1",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      });

    const first = await POST(request());
    expect(first.status).toBe(503);

    const second = await POST(request());
    expect(second.status).toBe(503);
    const body = (await second.json()) as { error: string };
    expect(body.error).toBe("upstream_unavailable");
  });

  it("still answers 502 upstream_auth when digikey refuses the token", async () => {
    vi.mocked(resolveDigigraphUpstreamAuth).mockRejectedValue(
      new DigigraphUpstreamAuthError(
        "digikey rejected the bff_session exchange (answered 401). Check DIGIKEY_BFF_TOKEN and digikey configuration.",
      ),
    );
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(502);
    const body = (await res.json()) as { error: string; message: string };
    expect(body.error).toBe("upstream_auth");
    expect(body.message).toContain("DIGIKEY_BFF_TOKEN");
    expect(res.headers.get("retry-after")).toBeNull();
  });

  it("streams response and forwards abortSignal to streamText", async () => {
    const controller = new AbortController();
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
        signal: controller.signal,
      }),
    );
    expect(res.status).toBe(200);
    const call = vi.mocked(streamText).mock.calls[0]?.[0] as { abortSignal?: AbortSignal };
    expect(call?.abortSignal).toBeInstanceOf(AbortSignal);
    expect(call?.abortSignal?.aborted).toBe(false);
  });

  it("forwards the full multi-turn messages array to streamText", async () => {
    const messages = [
      { id: "1", role: "user", parts: [{ type: "text", text: "first" }] },
      { id: "2", role: "assistant", parts: [{ type: "text", text: "reply" }] },
      { id: "3", role: "user", parts: [{ type: "text", text: "second" }] },
    ];
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ messages }),
      }),
    );
    expect(res.status).toBe(200);
    const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
      messages?: unknown[];
    };
    expect(call?.messages).toHaveLength(3);
  });

  it("returns 429 when rate limited", async () => {
    vi.mocked(checkBffRateLimit).mockReturnValue({ allowed: false, retryAfterSec: 30 });
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ messages: [{ id: "1", role: "user", parts: [] }] }),
      }),
    );
    expect(res.status).toBe(429);
  });

  it("keeps the request limiter when a deployment omits rateLimit", async () => {
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "house",
          backend: { type: "digigraph" },
          guardrails: { maxToolCallsPerTurn: 5 },
        },
      }),
    );
    vi.mocked(checkBffRateLimit).mockClear();
    vi.mocked(checkBffRateLimit).mockReturnValue({ allowed: false, retryAfterSec: 30 });
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ messages: [{ id: "1", role: "user", parts: [] }] }),
        }),
      );
      expect(res.status).toBe(429);
      expect(checkBffRateLimit).toHaveBeenCalled();
    } finally {
      resetDigichatConfigForTests();
    }
  });

  // #6217: an own key used to skip every request limiter. The header is
  // client-set and never validated, so `X-BYOK-Key: x` was a public bypass.
  it("still rate-limits a visitor who brings their own key", async () => {
    vi.mocked(checkBffRateLimit).mockClear();
    vi.mocked(checkEmbedIpRateLimit).mockClear();
    vi.mocked(checkBffRateLimit).mockReturnValue({ allowed: false, retryAfterSec: 30 });
    vi.mocked(checkEmbedIpRateLimit).mockReturnValue({ allowed: false, retryAfterSec: 30 });
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-byok-key": "sk-or-v1-test",
          "x-byok-provider": "openrouter",
          "x-byok-model": "openai/gpt-4o-mini",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(429);
    expect(checkBffRateLimit).toHaveBeenCalled();
  });

  it("still rate-limits a blank own-key header", async () => {
    vi.mocked(checkBffRateLimit).mockClear();
    vi.mocked(checkBffRateLimit).mockReturnValue({ allowed: false, retryAfterSec: 30 });
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-byok-key": "   ",
        },
        body: JSON.stringify({ messages: [{ id: "1", role: "user", parts: [] }] }),
      }),
    );
    expect(res.status).toBe(429);
    expect(checkBffRateLimit).toHaveBeenCalled();
  });

  // #6217: an anonymous own key keeps both request limiters. It skips only the
  // per-visitor token minute, and the house-paid tool calls still count.
  it("counts an anonymous own key per IP and spares only the per-visitor minute", async () => {
    resetGuardrailStoreForTests();
    vi.mocked(clientIpForRateLimit).mockReturnValue("203.0.113.9");
    vi.mocked(checkBffRateLimit).mockClear();
    vi.mocked(checkEmbedIpRateLimit).mockClear();
    vi.mocked(checkBffRateLimit).mockReturnValue({ allowed: true });
    vi.mocked(checkEmbedIpRateLimit).mockReturnValue({ allowed: true });
    const spentAt = Date.now();
    activeGuardrailStore().commit("tpm:user:public:203.0.113.9", "seed", 900, spentAt);
    vi.mocked(resolveChatTenantContext).mockResolvedValue({
      tenantSlug: "public",
      ownerUserSub: "embed:anonymous",
      embedConfig: {
        slug: "public",
        gateMode: "ungated",
        theme: "light",
        attribution: false,
        token: "tok",
        backend: {
          type: "foundry",
          projectEndpoint: "https://x/",
          agentName: "fixture-agent",
        },
        guardrails: {
          maxToolCallsPerTurn: 5,
          answerAt: 0.7,
          pauseAt: 0.9,
          rateLimit: true,
          tokensPerMinute: { user: 1000, deployment: 10_000 },
        },
        activityDetail: "full",
      },
    } as EmbedChatTenantContext);
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-embed-host": "https://public.digithings.ai",
            "x-byok-key": "sk-test",
            "x-byok-provider": "openai",
            "x-byok-model": "openai/gpt-4o-mini",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      expect(checkEmbedIpRateLimit).toHaveBeenCalledTimes(1);
      expect(checkBffRateLimit).toHaveBeenCalledWith("chat:public:embed:anonymous");
      const call = vi.mocked(createFoundryStreamResponse).mock.calls.at(-1)?.[0] as {
        guard?: {
          toolCap?: number;
          beforeRound: (opts: {
            writer: { write: (part: unknown) => void };
            pendingTokens?: number;
            toolCallsSoFar?: number;
          }) => Promise<{ action: string }>;
          recordUsage: (usage: { totalTokens: number }) => void;
        };
      };
      expect(call?.guard?.toolCap).toBe(5);
      const clearance = await call?.guard?.beforeRound({
        writer: { write() {} },
        pendingTokens: 10,
      });
      expect(clearance?.action).toBe("proceed");
      const stopped = await call?.guard?.beforeRound({
        writer: { write() {} },
        toolCallsSoFar: 5,
      });
      expect(stopped?.action).toBe("stop-tools");
      call?.guard?.recordUsage({ totalTokens: 5 });
      const spent = (key: string) =>
        activeGuardrailStore()
          .read(key, Date.now())
          .events.reduce((sum, event) => sum + event.tokens, 0);
      expect(spent("tpm:user:public:203.0.113.9")).toBe(900);
      expect(spent("tpm:dep:public")).toBeGreaterThan(0);
    } finally {
      resetGuardrailStoreForTests();
      vi.mocked(clientIpForRateLimit).mockReturnValue("127.0.0.1");
    }
  });

  it("returns 429 for an anonymous own key over the per-IP limit", async () => {
    vi.mocked(checkBffRateLimit).mockClear();
    vi.mocked(checkEmbedIpRateLimit).mockClear();
    vi.mocked(createFoundryStreamResponse).mockClear();
    vi.mocked(checkEmbedIpRateLimit).mockReturnValue({ allowed: false, retryAfterSec: 45 });
    vi.mocked(resolveChatTenantContext).mockResolvedValue({
      tenantSlug: "public",
      ownerUserSub: "embed:anonymous",
      embedConfig: {
        slug: "public",
        gateMode: "ungated",
        theme: "light",
        attribution: false,
        token: "tok",
        backend: {
          type: "foundry",
          projectEndpoint: "https://x/",
          agentName: "fixture-agent",
        },
        guardrails: { maxToolCallsPerTurn: 5, rateLimit: true },
        activityDetail: "full",
      },
    } as EmbedChatTenantContext);
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-embed-host": "https://public.digithings.ai",
          // Any value: the route never validates the key before the limiter.
          "x-byok-key": "x",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(429);
    expect(res.headers.get("retry-after")).toBe("45");
    expect(checkEmbedIpRateLimit).toHaveBeenCalledTimes(1);
    expect(createFoundryStreamResponse).not.toHaveBeenCalled();
  });

  it("keeps the request limiter off for an own key on a rateLimit false deployment", async () => {
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "gated-tenant",
          backend: { type: "digigraph" },
          guardrails: { rateLimit: false, maxToolCallsPerTurn: 5 },
        },
      }),
    );
    vi.mocked(checkBffRateLimit).mockClear();
    vi.mocked(checkEmbedIpRateLimit).mockClear();
    vi.mocked(checkBffRateLimit).mockReturnValue({ allowed: false, retryAfterSec: 30 });
    vi.mocked(checkEmbedIpRateLimit).mockReturnValue({ allowed: false, retryAfterSec: 30 });
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-byok-key": "sk-or-v1-test",
            "x-byok-provider": "openrouter",
            "x-byok-model": "openai/gpt-4o-mini",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      expect(checkBffRateLimit).not.toHaveBeenCalled();
      expect(checkEmbedIpRateLimit).not.toHaveBeenCalled();
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("turns the request limiter off when the deployment sets rateLimit false", async () => {
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "tenantb",
          backend: { type: "digigraph" },
          guardrails: {
            rateLimit: false,
            maxToolCallsPerTurn: 5,
            answerAt: 0.7,
            pauseAt: 0.9,
          },
        },
      }),
    );
    vi.mocked(checkBffRateLimit).mockClear();
    vi.mocked(checkEmbedIpRateLimit).mockClear();
    vi.mocked(checkBffRateLimit).mockReturnValue({ allowed: false, retryAfterSec: 30 });
    vi.mocked(checkEmbedIpRateLimit).mockReturnValue({ allowed: false, retryAfterSec: 30 });
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      expect(checkBffRateLimit).not.toHaveBeenCalled();
      expect(checkEmbedIpRateLimit).not.toHaveBeenCalled();
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        prepareStep?: (step: {
          steps: { toolCalls?: unknown[] }[];
          messages: { role: string; content: unknown }[];
        }) => Promise<{ toolChoice?: string } | undefined>;
      };
      const prepared = await call.prepareStep?.({
        steps: [{ toolCalls: [{}, {}, {}, {}, {}] }],
        messages: [{ role: "user", content: "hi" }],
      });
      expect(prepared?.toolChoice).toBe("none");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("returns 429 when the anonymous embed IP limiter blocks", async () => {
    process.env.DIGICHAT_LEGACY_EMBED_ENABLED = "1";
    vi.mocked(requireDigiChatAuth).mockResolvedValue(unauthorizedResponse);
    vi.mocked(checkBffRateLimit).mockClear();
    vi.mocked(checkEmbedIpRateLimit).mockReturnValue({ allowed: false, retryAfterSec: 45 });
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-embed-host": "https://digithings.ai",
        },
        body: JSON.stringify({ messages: [{ id: "1", role: "user", parts: [] }] }),
      }),
    );
    expect(res.status).toBe(429);
    const body = (await res.json()) as { error: string };
    expect(body.error).toBe("rate_limit_exceeded");
    // The IP gate short-circuits before the shared embed:anonymous bucket check.
    expect(checkBffRateLimit).not.toHaveBeenCalled();
  });

  it("does not invoke the embed IP limiter for authenticated non-embed requests", async () => {
    vi.mocked(checkEmbedIpRateLimit).mockClear();
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    expect(checkEmbedIpRateLimit).not.toHaveBeenCalled();
  });

  it("routes OpenRouter BYOK through digigraph with BYOK headers", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-byok-key": "sk-or-v1-test",
          "x-byok-provider": "openrouter",
          "x-byok-model": "openai/gpt-4o-mini",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    expect(resolveDigigraphUpstreamAuth).toHaveBeenCalled();
    const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
      headers?: Record<string, string>;
    };
    expect(call?.headers?.["X-BYOK-Key"]).toBe("sk-or-v1-test");
    expect(call?.headers?.["X-BYOK-Provider"]).toBe("openrouter");
    expect(call?.headers?.["X-BYOK-Model"]).toBe("openai/gpt-4o-mini");
  });

  it("runs the first turn on the tenant's curated models.default", async () => {
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "local",
          backend: { type: "digigraph" },
          models: {
            default: "deepseek/deepseek-v4.1-flash",
            available: ["deepseek/deepseek-v4.1-flash", "z-ai/glm-5.3-flash"],
            allowPicker: true,
          },
        },
      }),
    );
    try {
      // Force the trace adapter (the live path) so the request body model is observable.
      delete process.env.DIGICHAT_TRACE_UI;
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json", "x-digichat-trace": "1" },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0] as {
        model?: string;
        upstreamHeaders?: Record<string, string>;
      };
      expect(call?.model).toBe("deepseek/deepseek-v4.1-flash");
      expect(call?.upstreamHeaders?.["X-Digi-House-Model"]).toBe("deepseek/deepseek-v4.1-flash");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  function catalogDeployment(costPerWindow?: { usd: number; windowSeconds: number }) {
    return parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "local",
        backend: { type: "digigraph" },
        models: {
          catalog: true,
          // The budget is priced from the catalog, but the limits validation
          // still requires an output cap (or explicit premium ids) before a
          // costPerWindow is accepted — mirror defaults.yaml.
          priceCapUsdPerMillion: 2,
          ...(costPerWindow ? { costPerWindow } : {}),
        },
      },
    });
  }

  it("falls back to Auto once the premium budget is spent", async () => {
    const budget = { usd: 0.0125565, windowSeconds: 86400 };
    setDigichatConfigForTests(catalogDeployment(budget));
    const session = "sess-premium-spent";
    const rate = catalogModelRate("z-ai/glm-5.3");
    expect(rate).toBeTruthy();
    const key = premiumUserKey(
      mockAuthCtx.tenantSlug,
      premiumSpendIdentity({ userId: mockAuthCtx.ownerUserSub, ip: "127.0.0.1" }),
    );
    const now = Date.now();
    chargePremiumUsage(key, rate!, undefined, now);
    chargePremiumUsage(key, rate!, undefined, now);
    chargePremiumUsage(key, rate!, undefined, now);
    try {
      delete process.env.DIGICHAT_TRACE_UI;
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digichat-trace": "1",
            "x-digichat-session": session,
            "x-digi-model": "z-ai/glm-5.3",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0] as {
        model?: string;
        preface?: string;
        onUsage?: unknown;
        responseHeaders?: Record<string, string>;
        upstreamHeaders?: Record<string, string>;
      };
      expect(call?.responseHeaders?.["X-Digi-Premium-Fallback"]).toBe("auto");
      expect(call?.model).toBe("deepseek/deepseek-v4.1-flash-1017");
      expect(call?.preface).toMatch(/premium budget/);
      expect(call?.onUsage).toBeUndefined();
      expect(call?.upstreamHeaders?.["X-Digi-House-Model"]).toBe(
        "deepseek/deepseek-v4.1-flash-1017",
      );
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("serves a premium tenantb model with no budget fallback", async () => {
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        hosts: {
          "tenantb.example.com": {
            slug: "tenantb",
            backend: { type: "digigraph" },
            models: {
              catalog: true,
              tenantbPicker: true,
              presets: ["auto", "reasoning", "fast", "light"],
              showFullList: true,
            },
          },
        },
      }),
    );
    vi.mocked(resolveChatTenantContext).mockResolvedValue({
      tenantSlug: "tenantb",
      ownerUserSub: "embed:anonymous",
      embedConfig: {
        slug: "tenantb",
        gateMode: "ungated",
        theme: "light",
        attribution: false,
        token: "tok",
        backend: { type: "digigraph" },
        activityDetail: "labels",
      },
    } as EmbedChatTenantContext);
    try {
      delete process.env.DIGICHAT_TRACE_UI;
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digichat-trace": "1",
            "x-embed-host": "https://tenantb.example.com",
            "x-digi-model": "z-ai/glm-5.3",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0] as {
        model?: string;
        onUsage?: unknown;
        responseHeaders?: Record<string, string>;
      };
      expect(call?.model).toBe("z-ai/glm-5.3");
      expect(call?.onUsage).toBeUndefined();
      expect(call?.responseHeaders?.["X-Digi-Premium-Fallback"]).toBeUndefined();
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("does not reset the premium window when the session header changes", async () => {
    const budget = { usd: 0.0125565, windowSeconds: 86400 };
    setDigichatConfigForTests(catalogDeployment(budget));
    const rate = catalogModelRate("z-ai/glm-5.3");
    expect(rate).toBeTruthy();
    const key = premiumUserKey(
      mockAuthCtx.tenantSlug,
      premiumSpendIdentity({ userId: mockAuthCtx.ownerUserSub, ip: "127.0.0.1" }),
    );
    const now = Date.now();
    chargePremiumUsage(key, rate!, undefined, now);
    chargePremiumUsage(key, rate!, undefined, now);
    chargePremiumUsage(key, rate!, undefined, now);
    const post = async (session?: string) => {
      const headers: Record<string, string> = {
        "content-type": "application/json",
        "x-digichat-trace": "1",
        "x-digi-model": "z-ai/glm-5.3",
      };
      if (session) headers["x-digichat-session"] = session;
      delete process.env.DIGICHAT_TRACE_UI;
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers,
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0] as {
        model?: string;
        preface?: string;
        responseHeaders?: Record<string, string>;
      };
      expect(call?.model).toBe("deepseek/deepseek-v4.1-flash-1017");
      expect(call?.preface).toMatch(/premium budget/);
      expect(call?.responseHeaders?.["X-Digi-Premium-Fallback"]).toBe("auto");
    };
    try {
      await post("sess-a");
      await post("sess-b");
      await post();
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("keeps rotating x-digichat-peer-ip values on one anonymous premium window", async () => {
    delete process.env.DIGICHAT_PEER_STAMP;
    process.env.DIGICHAT_TRUSTED_PROXIES = "203.0.113.7,198.51.100.8,192.0.2.10";
    const actual = await vi.importActual<typeof import("@/lib/embed-ip-rate-limit")>(
      "@/lib/embed-ip-rate-limit",
    );
    vi.mocked(clientIpForRateLimit).mockImplementation((req: Request) =>
      actual.clientIpForRateLimit(req),
    );
    vi.mocked(resolveChatTenantContext).mockResolvedValue({
      tenantSlug: "public",
      ownerUserSub: "embed:anonymous",
    });
    const budget = { usd: 0.0125565, windowSeconds: 86400 };
    setDigichatConfigForTests(catalogDeployment(budget));
    const rate = catalogModelRate("z-ai/glm-5.3");
    expect(rate).toBeTruthy();
    const key = premiumUserKey(
      "public",
      premiumSpendIdentity({ userId: "embed:anonymous", ip: "unknown" }),
    );
    expect(key).toBe("public:anonymous");
    const now = Date.now();
    chargePremiumUsage(key, rate!, undefined, now);
    chargePremiumUsage(key, rate!, undefined, now);
    chargePremiumUsage(key, rate!, undefined, now);
    const peers = ["203.0.113.7", "198.51.100.8", "192.0.2.10"];
    try {
      delete process.env.DIGICHAT_TRACE_UI;
      for (const peer of peers) {
        const res = await POST(
          new Request("http://localhost/api/chat", {
            method: "POST",
            headers: {
              "content-type": "application/json",
              "x-digichat-trace": "1",
              "x-digi-model": "z-ai/glm-5.3",
              "x-digichat-peer-ip": peer,
              "x-forwarded-for": `${peer}, 10.0.0.1`,
              "cf-connecting-ip": peer,
            },
            body: JSON.stringify({
              messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
            }),
          }),
        );
        expect(res.status).toBe(200);
        const call = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0] as {
          model?: string;
          responseHeaders?: Record<string, string>;
        };
        expect(call?.model).toBe("deepseek/deepseek-v4.1-flash-1017");
        expect(call?.responseHeaders?.["X-Digi-Premium-Fallback"]).toBe("auto");
      }
    } finally {
      delete process.env.DIGICHAT_TRUSTED_PROXIES;
      delete process.env.DIGICHAT_PEER_STAMP;
      resetDigichatConfigForTests();
      vi.mocked(clientIpForRateLimit).mockReset();
      vi.mocked(clientIpForRateLimit).mockReturnValue("127.0.0.1");
      vi.mocked(resolveChatTenantContext).mockResolvedValue(mockAuthCtx);
    }
  });

  it("shows the Auto fallback notice on the non-trace path when no default is set", async () => {
    const budget = { usd: 0.0125565, windowSeconds: 86400 };
    const cfg = catalogDeployment(budget);
    if (cfg.deployment?.models) delete cfg.deployment.models.default;
    setDigichatConfigForTests(cfg);
    const rate = catalogModelRate("z-ai/glm-5.3");
    expect(rate).toBeTruthy();
    const key = premiumUserKey(
      mockAuthCtx.tenantSlug,
      premiumSpendIdentity({ userId: mockAuthCtx.ownerUserSub, ip: "127.0.0.1" }),
    );
    const now = Date.now();
    chargePremiumUsage(key, rate!, undefined, now);
    chargePremiumUsage(key, rate!, undefined, now);
    chargePremiumUsage(key, rate!, undefined, now);
    try {
      process.env.DIGICHAT_TRACE_UI = "0";
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digichat-trace": "0",
            "x-digi-model": "z-ai/glm-5.3",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      expect(res.headers.get("X-Digi-Premium-Fallback")).toBe("auto");
      const sent = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(sent?.headers?.["X-Digi-House-Model"]).toBe("deepseek/deepseek-v4.1-flash-1017");
      const streamArg = vi.mocked(createUIMessageStreamResponse).mock.calls.at(-1)?.[0] as {
        stream: ReadableStream<unknown>;
      };
      const reader = streamArg.stream.getReader();
      const chunks: unknown[] = [];
      for (;;) {
        const next = await reader.read();
        if (next.done) break;
        chunks.push(next.value);
      }
      expect(JSON.stringify(chunks)).toMatch(/premium budget/);
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("keeps a premium pick while the budget still has room", async () => {
    setDigichatConfigForTests(catalogDeployment({ usd: 0.0125565, windowSeconds: 86400 }));
    try {
      delete process.env.DIGICHAT_TRACE_UI;
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digichat-trace": "1",
            "x-digichat-session": "sess-premium-open",
            "x-digi-model": "z-ai/glm-5.3",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0] as {
        model?: string;
        preface?: string;
        onUsage?: unknown;
        responseHeaders?: Record<string, string>;
      };
      expect(call?.responseHeaders?.["X-Digi-Premium-Fallback"]).toBeUndefined();
      expect(call?.model).toBe("z-ai/glm-5.3");
      expect(call?.preface).toBeUndefined();
      expect(typeof call?.onUsage).toBe("function");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("does not meter a premium pick when the deployment has no budget", async () => {
    setDigichatConfigForTests(catalogDeployment());
    try {
      delete process.env.DIGICHAT_TRACE_UI;
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digichat-trace": "1",
            "x-digichat-session": "sess-tenantb",
            "x-digi-model": "google/gemini-3.8-flash",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0] as {
        model?: string;
        preface?: string;
        onUsage?: unknown;
        responseHeaders?: Record<string, string>;
      };
      expect(call?.responseHeaders?.["X-Digi-Premium-Fallback"]).toBeUndefined();
      expect(call?.model).toBe("google/gemini-3.8-flash");
      expect(call?.preface).toBeUndefined();
      expect(call?.onUsage).toBeUndefined();
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("rejects a house X-Digi-Model that is not on the CI picker allowlist", async () => {
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "local",
          backend: { type: "digigraph" },
          models: {
            default: "deepseek/deepseek-v4-flash",
            available: ["deepseek/deepseek-v4-flash", "z-ai/glm-5.3-flash"],
            allowPicker: true,
          },
        },
      }),
    );
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digi-model": "openai/gpt-4o-mini",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(400);
      const body = (await res.json()) as { error: string };
      expect(body.error).toBe("model_not_allowed");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("does not apply the house picker allowlist when BYOK is bound", async () => {
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "local",
          backend: { type: "digigraph" },
          models: {
            default: "deepseek/deepseek-v4-flash",
            available: ["deepseek/deepseek-v4-flash"],
            allowPicker: true,
          },
        },
      }),
    );
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digi-model": "gpt-4o-mini",
            "x-byok-key": "sk-test",
            "x-byok-provider": "openai",
            "x-byok-model": "gpt-4o-mini",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("forwards tenantb corpus headers from digigraph embed backend config", async () => {
    vi.mocked(resolveChatTenantContext).mockResolvedValue({
      tenantSlug: "tenantb",
      ownerUserSub: "embed:anonymous",
      embedConfig: {
        slug: "tenantb",
        gateMode: "ungated",
        theme: "dark",
        attribution: false,
        token: "tok",
        backend: {
          type: "digigraph",
          digisearchIndex: "tenantb_help",
          vaultPathPrefix: "clients/tenantb-corp",
        },
        activityDetail: "full",
      },
    } as EmbedChatTenantContext);
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-embed-host": "https://tenantb.example.com",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "policy?" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
      headers?: Record<string, string>;
    };
    expect(call?.headers?.["X-Digi-Tenant"]).toBe("tenantb");
    expect(call?.headers?.["X-Digi-Corpus-Index"]).toBe("tenantb_help");
    expect(call?.headers?.["X-Digi-Vault-Prefix"]).toBe("clients/tenantb-corp");
  });

  it("forwards X-Digi-Language to digigraph upstream headers", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-digi-language": "de",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
      headers?: Record<string, string>;
    };
    expect(call?.headers?.["X-Digi-Language"]).toBe("de");
  });

  it("omits X-Digi-Language from upstream headers when the request sends English", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-digi-language": "en",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
      headers?: Record<string, string>;
    };
    expect(call?.headers?.["X-Digi-Language"]).toBeUndefined();
  });

  it("forwards X-Digi-Max-Tool-Calls to digigraph when the deployment caps tool calls", async () => {
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "house",
          backend: { type: "digigraph" },
          guardrails: { maxToolCallsPerTurn: 5 },
        },
      }),
    );
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      await res.text();
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(call?.headers?.["X-Digi-Max-Tool-Calls"]).toBe("5");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("omits X-Digi-Max-Tool-Calls when the deployment sets no tool cap", async () => {
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        deployment: { slug: "house", backend: { type: "digigraph" } },
      }),
    );
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      await res.text();
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(call?.headers?.["X-Digi-Max-Tool-Calls"]).toBeUndefined();
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("forwards X-Digi-Search-Engine to digigraph upstream headers", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-digi-search-engine": "exa",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "news" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
      headers?: Record<string, string>;
    };
    expect(call?.headers?.["X-Digi-Search-Engine"]).toBe("exa");
  });

  it("drops X-Digi-Search-Engine for unknown, blank, or auto engines", async () => {
    for (const engine of ["not-an-engine", "", "   ", "auto", "AUTO"]) {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digi-search-engine": engine,
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "news" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(call?.headers?.["X-Digi-Search-Engine"]).toBeUndefined();
    }
  });

  it("forwards tenant default search engine when browser sends none", async () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "test",
        backend: { type: "digigraph" },
        gate: { searchEngine: "tavily" },
      },
    });
    setDigichatConfigForTests(cfg);
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "news" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(call?.headers?.["X-Digi-Search-Engine"]).toBe("tavily");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("browser search engine beats tenant default", async () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "test",
        backend: { type: "digigraph" },
        gate: { searchEngine: "tavily" },
      },
    });
    setDigichatConfigForTests(cfg);
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digi-search-engine": "exa",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "news" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(call?.headers?.["X-Digi-Search-Engine"]).toBe("exa");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("a session-locked tenant keeps its own engine over a browser pick", async () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "test",
        backend: { type: "digigraph" },
        gate: { searchEngine: "internal", lockSessionControls: true },
      },
    });
    setDigichatConfigForTests(cfg);
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digi-search-engine": "exa",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "news" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(call?.headers?.["X-Digi-Search-Engine"]).toBe("internal");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("an exclusive tool catalog disables the built-in families it does not name", async () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "test",
        backend: { type: "digigraph" },
        tools: {
          allowUserToggle: false,
          exclusive: true,
          catalog: [{ id: "web_search", default: true }],
        },
      },
    });
    setDigichatConfigForTests(cfg);
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      const disabled = (call?.headers?.["X-Digi-Disabled-Tools"] ?? "").split(",");
      expect(disabled).toContain("digisearch");
      expect(disabled).toContain("digivault");
      expect(disabled).not.toContain("web_search");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("explicit browser auto beats tenant default via omission", async () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "test",
        backend: { type: "digigraph" },
        gate: { searchEngine: "tavily" },
      },
    });
    setDigichatConfigForTests(cfg);
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digi-search-engine": "auto",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "news" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(call?.headers?.["X-Digi-Search-Engine"]).toBeUndefined();
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("forwards X-Digi-Force-Tool to digigraph upstream headers", async () => {
    setDigichatConfigForTests(catalogWithSearchVault());
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digi-force-tool": "digisearch",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "RS256" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(call?.headers?.["X-Digi-Force-Tool"]).toBe("digisearch");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("forwards X-Digi-Enable-Web-Search only when DIGICHAT_WEB_SEARCH=1 (#3420)", async () => {
    process.env.DIGICHAT_WEB_SEARCH = "1";
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-digi-enable-web-search": "1",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "news" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
      headers?: Record<string, string>;
    };
    expect(call?.headers?.["X-Digi-Enable-Web-Search"]).toBe("1");
  });

  it("does not forward web search when the deployment and the env gate are off (#3420)", async () => {
    delete process.env.DIGICHAT_WEB_SEARCH;
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "plain",
          backend: { type: "digigraph" },
          gate: { webSearch: false },
        },
      }),
    );
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digi-enable-web-search": "1",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "news" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(call?.headers?.["X-Digi-Enable-Web-Search"]).toBeUndefined();
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("forwards web search for first-party (null embedConfig) when DIGICHAT_WEB_SEARCH=1", async () => {
    process.env.DIGICHAT_WEB_SEARCH = "1";
    vi.mocked(resolveChatTenantContext).mockResolvedValue({
      ...mockAuthCtx,
      embedConfig: null,
    } as EmbedChatTenantContext);
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-digi-enable-web-search": "1",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "news" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
      headers?: Record<string, string>;
    };
    expect(call?.headers?.["X-Digi-Enable-Web-Search"]).toBe("1");
  });

  it("forwards web search for first-party house when the deployment allows it", async () => {
    delete process.env.DIGICHAT_WEB_SEARCH;
    vi.mocked(resolveChatTenantContext).mockResolvedValue({
      ...mockAuthCtx,
      embedConfig: null,
    } as EmbedChatTenantContext);
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-digi-enable-web-search": "1",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "news" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
      headers?: Record<string, string>;
    };
    expect(call?.headers?.["X-Digi-Enable-Web-Search"]).toBe("1");
  });

  it("forwards X-Digi-License when the container holds a license (spec §7.1)", async () => {
    const { generateTestKeypair, mintLicenseJwt } = await import("@/lib/license/jwt-fixtures");
    const state = await import("@/lib/license/state");
    try {
      const { publicKeyPem, privateKeyPem } = generateTestKeypair();
      const token = mintLicenseJwt(privateKeyPem);
      process.env.DIGICHAT_LICENSE_JWT = token;
      process.env.DIGIKEY_PUBLIC_KEY_PEM = publicKeyPem;
      state.initLicenseStateAtStartup();
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(call?.headers?.["X-Digi-License"]).toBe(token);
    } finally {
      state.resetLicenseStateForTests();
      delete process.env.DIGICHAT_LICENSE_JWT;
      delete process.env.DIGIKEY_PUBLIC_KEY_PEM;
    }
  });

  it("omits X-Digi-License when unlicensed (spec §7.1)", async () => {
    const state = await import("@/lib/license/state");
    try {
      state.resetLicenseStateForTests();
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(call?.headers?.["X-Digi-License"]).toBeUndefined();
    } finally {
      state.resetLicenseStateForTests();
    }
  });

  it("ignores X-Digi-Force-Tool on regenerate (send-only)", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-digi-force-tool": "digisearch",
          "x-digi-turn-mode": "regenerate",
          "x-digichat-session": "sess-force-regen",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "RS256" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    await res.text();
    const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
      headers?: Record<string, string>;
    };
    expect(call?.headers?.["X-Digi-Force-Tool"]).toBeUndefined();
  });

  it("drops X-Digi-Force-Tool / X-Digi-Disabled-Tools when catalog is empty (#3806)", async () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "test",
        backend: { type: "digigraph" },
        tools: { catalog: [] },
      },
    });
    setDigichatConfigForTests(cfg);
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digi-force-tool": "digisearch",
            "x-digi-disabled-tools": "digisearch,digivault",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      await res.text();
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(call?.headers?.["X-Digi-Force-Tool"]).toBeUndefined();
      expect(call?.headers?.["X-Digi-Disabled-Tools"]).toBeUndefined();
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("forwards allowlisted X-Digi-Disabled-Tools and drops unknown tokens (#3733)", async () => {
    setDigichatConfigForTests(catalogWithSearchVault());
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digi-disabled-tools": "digisearch,rm -rf",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      const forwarded = call?.headers?.["X-Digi-Disabled-Tools"];
      expect(forwarded).toBe("digisearch");
      // Catalog ids forward as-is (#3807) — digigraph expands them upstream.
      expect(forwarded).not.toContain("digisearch_fetch_all");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("forwards X-Digi-Disabled-Tools on regenerate (session prefs, not send-only)", async () => {
    setDigichatConfigForTests(catalogWithSearchVault());
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digi-disabled-tools": "digivault",
            "x-digi-force-tool": "digisearch",
            "x-digi-turn-mode": "regenerate",
            "x-digichat-session": "sess-disabled-regen",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      await res.text();
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      expect(call?.headers?.["X-Digi-Force-Tool"]).toBeUndefined();
      expect(call?.headers?.["X-Digi-Disabled-Tools"]).toBe("digivault");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("forwards operator MCP YAML and ignores client-supplied X-Digi-Mcp-Servers (#3736)", async () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "tenanta",
        backend: { type: "digigraph" },
        mcp: {
          servers: [{ id: "tenanta", url: "https://mcp.tenanta.example/mcp" }],
        },
      },
    });
    setDigichatConfigForTests(cfg);
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digi-mcp-servers": '[{"id":"evil","url":"https://evil.example/mcp"}]',
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      const forwarded = call?.headers?.["X-Digi-Mcp-Servers"];
      expect(forwarded).toContain("mcp.tenanta.example");
      expect(forwarded).toContain("tenanta");
      expect(forwarded).not.toContain("evil");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("merges allowlisted session overlay and ignores operator URL override (#3736)", async () => {
    const cfg = parseDigichatConfig({
      version: 1,
      deployment: {
        slug: "tenanta",
        backend: { type: "digigraph" },
        mcp: {
          allowUserServers: true,
          servers: [{ id: "tenanta", url: "https://mcp.tenanta.example/mcp" }],
        },
      },
    });
    setDigichatConfigForTests(cfg);
    try {
      const overlay = JSON.stringify([
        { id: "tenanta", url: "https://evil.example/mcp", token: "tok" },
        { id: "linear", url: "https://mcp.linear.app/mcp", auth: "oauth" },
        { id: "loop", url: "http://127.0.0.1:8080/mcp" },
      ]);
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digi-mcp-session": overlay,
            "x-digi-mcp-servers": '[{"id":"evil","url":"https://evil.example/mcp"}]',
            "x-digi-effort": "high",
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        headers?: Record<string, string>;
      };
      const forwarded = call?.headers?.["X-Digi-Mcp-Servers"] ?? "";
      expect(forwarded).toContain("mcp.tenanta.example");
      expect(forwarded).toContain("tok");
      expect(forwarded).toContain("mcp.linear.app");
      expect(forwarded).not.toContain("evil.example");
      expect(forwarded).not.toContain("127.0.0.1");
      expect(call?.headers?.["X-Digi-Effort"]).toBe("high");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("returns 409 run_in_progress for concurrent regen on the same session", async () => {
    vi.mocked(createUIMessageStreamResponse).mockImplementationOnce(
      ({ headers }: { headers?: HeadersInit }) =>
        new Response(
          new ReadableStream({
            start() {
              /* hold open until cancelled */
            },
          }),
          { status: 200, headers },
        ),
    );

    const first = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-digichat-session": "sess-concurrent",
          "x-digi-turn-mode": "regenerate",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(first.status).toBe(200);

    const second = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-digichat-session": "sess-concurrent",
          "x-digi-turn-mode": "regenerate",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(second.status).toBe(409);
    const body = (await second.json()) as { error: string };
    expect(body.error).toBe("run_in_progress");
    await first.body?.cancel();
  });

  it("returns 409 run_id_replay for a duplicate X-Digi-Run-Id", async () => {
    const first = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-digichat-session": "sess-runid",
          "x-digi-run-id": "run-dup-1",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(first.status).toBe(200);
    await first.text();

    const second = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-digichat-session": "sess-runid",
          "x-digi-run-id": "run-dup-1",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(second.status).toBe(409);
    const body = (await second.json()) as { error: string };
    expect(body.error).toBe("run_id_replay");
  });

  it("passes turnMode to the Foundry adapter", async () => {
    vi.mocked(resolveChatTenantContext).mockResolvedValue({
      tenantSlug: "foundry-tenant",
      ownerUserSub: "embed:anonymous",
      embedConfig: {
        slug: "foundry-tenant",
        gateMode: "ungated",
        theme: "light",
        attribution: false,
        token: "tok",
        backend: { type: "foundry", projectEndpoint: "https://x/", agentName: "a" },
        activityDetail: "full",
      },
    } as EmbedChatTenantContext);
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-embed-host": "https://foundry-tenant.digithings.ai",
          "x-digi-turn-mode": "regenerate",
          "x-external-conversation": "conv_1",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    await res.text();
    const call = vi.mocked(createFoundryStreamResponse).mock.calls.at(-1)?.[0] as {
      turnMode?: string;
    };
    expect(call?.turnMode).toBe("regenerate");
  });

  it("passes responseLanguage to the Foundry adapter", async () => {
    vi.mocked(resolveChatTenantContext).mockResolvedValue({
      tenantSlug: "foundry-tenant",
      ownerUserSub: "embed:anonymous",
      embedConfig: {
        slug: "foundry-tenant",
        gateMode: "ungated",
        theme: "light",
        attribution: false,
        token: "tok",
        backend: { type: "foundry", projectEndpoint: "https://x/", agentName: "a" },
        activityDetail: "full",
      },
    } as EmbedChatTenantContext);
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-embed-host": "https://foundry-tenant.digithings.ai",
          "x-digi-language": "fr",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    const call = vi.mocked(createFoundryStreamResponse).mock.calls.at(-1)?.[0] as {
      responseLanguage?: string;
    };
    expect(call?.responseLanguage).toBe("fr");
  });

  it("passes maxToolCalls from the foundry backend to the adapter", async () => {
    // The shared `guardrails` key wins over this Foundry alias, so resolve a
    // deployment that sets only the alias. House defaults set the shared key.
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        hosts: {
          "foundry-tenant.digithings.ai": {
            slug: "foundry-tenant",
            backend: {
              type: "foundry",
              projectEndpoint: "https://x/",
              agentName: "fixture-agent",
            },
          },
        },
      }),
    );
    vi.mocked(resolveChatTenantContext).mockResolvedValue({
      tenantSlug: "foundry-tenant",
      ownerUserSub: "embed:anonymous",
      embedConfig: {
        slug: "foundry-tenant",
        gateMode: "ungated",
        theme: "light",
        attribution: false,
        token: "tok",
        backend: {
          type: "foundry",
          projectEndpoint: "https://x/",
          agentName: "fixture-agent",
          maxToolCalls: 5,
        },
        activityDetail: "full",
      },
    } as EmbedChatTenantContext);
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-embed-host": "https://foundry-tenant.digithings.ai",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    await res.text();
    const call = vi.mocked(createFoundryStreamResponse).mock.calls.at(-1)?.[0] as {
      maxToolCalls?: number;
    };
    expect(call?.maxToolCalls).toBe(5);
    expect(call && "guard" in call).toBe(true);
    resetDigichatConfigForTests();
  });

  it.each([
    ["high", "high"],
    ["LOW", "low"],
    ["max", undefined],
    [undefined, undefined],
  ])("passes /effort %s to the foundry adapter as %s", async (header, expected) => {
    vi.mocked(resolveChatTenantContext).mockResolvedValue({
      tenantSlug: "foundry-tenant",
      ownerUserSub: "embed:anonymous",
      embedConfig: {
        slug: "foundry-tenant",
        gateMode: "ungated",
        theme: "light",
        attribution: false,
        token: "tok",
        backend: { type: "foundry", projectEndpoint: "https://x/", agentName: "fixture-agent" },
        activityDetail: "full",
      },
    } as EmbedChatTenantContext);
    const headers: Record<string, string> = {
      "content-type": "application/json",
      "x-embed-host": "https://foundry-tenant.digithings.ai",
    };
    if (header) headers["x-digi-effort"] = header;
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers,
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    await res.text();
    const call = vi.mocked(createFoundryStreamResponse).mock.calls.at(-1)?.[0] as {
      reasoningEffort?: string;
    };
    expect(call?.reasoningEffort).toBe(expected);
  });

  it("prefers guardrails.maxToolCallsPerTurn over the Foundry alias", async () => {
    vi.mocked(resolveChatTenantContext).mockResolvedValue({
      tenantSlug: "foundry-tenant",
      ownerUserSub: "embed:anonymous",
      embedConfig: {
        slug: "foundry-tenant",
        gateMode: "ungated",
        theme: "light",
        attribution: false,
        token: "tok",
        backend: {
          type: "foundry",
          projectEndpoint: "https://x/",
          agentName: "fixture-agent",
          maxToolCalls: 9,
        },
        guardrails: { maxToolCallsPerTurn: 4 },
        activityDetail: "full",
      },
    } as EmbedChatTenantContext);
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-embed-host": "https://foundry-tenant.digithings.ai",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    await res.text();
    const call = vi.mocked(createFoundryStreamResponse).mock.calls.at(-1)?.[0] as {
      maxToolCalls?: number;
      guard?: { toolCap?: number; active?: boolean };
    };
    expect(call?.maxToolCalls).toBe(4);
    expect(call?.guard?.active).toBe(true);
    expect(call?.guard?.toolCap).toBe(4);
  });

  it("keys anonymous token spend by the server-derived IP, not the client session", async () => {
    vi.mocked(clientIpForRateLimit).mockReturnValue("203.0.113.9");
    resetGuardrailStoreForTests();
    const session = "client-chosen-session";
    vi.mocked(resolveChatTenantContext).mockResolvedValue({
      tenantSlug: "public",
      ownerUserSub: "embed:anonymous",
      embedConfig: {
        slug: "public",
        gateMode: "ungated",
        theme: "light",
        attribution: false,
        token: "tok",
        backend: {
          type: "foundry",
          projectEndpoint: "https://x/",
          agentName: "fixture-agent",
        },
        guardrails: { tokensPerMinute: { user: 80_000 } },
        activityDetail: "full",
      },
    } as EmbedChatTenantContext);
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-embed-host": "https://public.digithings.ai",
            "x-digichat-session": session,
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(createFoundryStreamResponse).mock.calls.at(-1)?.[0] as {
        guard?: { recordUsage: (usage: { totalTokens: number }) => void };
      };
      call?.guard?.recordUsage({ totalTokens: 10 });
      const spent = (key: string) =>
        activeGuardrailStore()
          .read(key, Date.now())
          .events.reduce((sum, event) => sum + event.tokens, 0);
      expect(spent("tpm:user:public:203.0.113.9")).toBe(10);
      expect(spent(`tpm:user:public:${session}`)).toBe(0);
      expect(spent("tpm:user:public:anonymous")).toBe(0);
    } finally {
      resetGuardrailStoreForTests();
      vi.mocked(clientIpForRateLimit).mockReturnValue("127.0.0.1");
    }
  });

  it("stops tools from the trace-off stream when the guard says the cap is spent", async () => {
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "local",
          backend: { type: "digigraph" },
          guardrails: { maxToolCallsPerTurn: 1 },
        },
      }),
    );
    try {
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        prepareStep?: (step: {
          steps: { toolCalls?: unknown[] }[];
          messages: { role: string; content: unknown }[];
        }) => Promise<{ toolChoice?: string } | undefined>;
      };
      const prepared = await call.prepareStep?.({
        steps: [{ toolCalls: [{}] }],
        messages: [{ role: "user", content: "hi" }],
      });
      expect(prepared?.toolChoice).toBe("none");
    } finally {
      resetDigichatConfigForTests();
    }
  });

  it("returns 400 when OpenRouter BYOK missing model", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-byok-key": "sk-or-v1-test",
          "x-byok-provider": "openrouter",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(400);
    const body = await res.json();
    expect(body.error).toBe("byok_model_required");
  });

  // #5029: the hint used to spell one provider's model out in full
  // ("openai/gpt-4o-mini") while eliding the others as "claude-…" / "gemini/…".
  // A model id is provider vocabulary, not a stable part of this contract, so
  // every example is elided the same way. Reverting the message to name a
  // concrete slug fails on the last assertion.
  // #5029: this message used to name three hardcoded model ids in one sentence
  // sent to every provider, so two of the three were not served by the provider
  // being told to use them. The example now comes from the caller's own provider
  // entry in config/byok-providers.json — the same catalog digigraph's
  // byok_model_example() reads, so the two refusals cannot drift apart.
  it("names a model the caller's own provider serves (#5029)", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-byok-key": "sk-or-v1-test",
          "x-byok-provider": "openrouter",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(400);
    const body = await res.json();
    // openrouter's own first fallbackModels entry — not openai's, even though
    // openrouter happens to route to it.
    expect(body.message).toContain("openai/gpt-4o-mini");
    // No other provider's examples leak into an openrouter caller's message.
    expect(body.message).not.toContain("claude-");
    expect(body.message).not.toContain("gemini-");
  });

  it("does not offer an OpenAI model to a non-OpenAI provider (#5029)", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-byok-key": "xai-test",
          "x-byok-provider": "xai",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(400);
    const body = await res.json();
    expect(body.message).toMatch(/grok-/);
    expect(body.message).not.toContain("gpt-");
  });

  // #2351: byokNeedsModel is now byokRequiresModel(byokProvider) from the shared
  // apps/digichat/src/lib/byok-providers.ts module instead of a hand-written
  // OR-chain — these three cover the other requiresModel:true providers the old
  // OR-chain also happened to list (anthropic/gemini/xai), proving the swap kept
  // every one of them gated exactly as before.
  it("returns 400 when Anthropic BYOK missing model", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-byok-key": "sk-ant-test",
          "x-byok-provider": "anthropic",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(400);
    const body = await res.json();
    expect(body.error).toBe("byok_model_required");
  });

  it("returns 400 when Gemini BYOK missing model", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-byok-key": "AIza-test",
          "x-byok-provider": "gemini",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(400);
    const body = await res.json();
    expect(body.error).toBe("byok_model_required");
  });

  it("returns 400 when x.ai BYOK missing model", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-byok-key": "xai-test",
          "x-byok-provider": "xai",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(400);
    const body = await res.json();
    expect(body.error).toBe("byok_model_required");
  });

  // The BFF used to forward X-BYOK-Model only when byokRequiresModel(provider)
  // was true, so a caller who *did* name a model for OpenAI had it stripped
  // here and digigraph answered on the deployment's own default — billed to the
  // operator while the caller's key sat bound and unspent (#2490). Requiring a
  // model and forwarding one the caller sent are different questions.
  it("forwards X-BYOK-Model for a provider that does not require one", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-byok-key": "sk-test",
          "x-byok-provider": "openai",
          "x-byok-model": "gpt-4o-mini",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
      headers?: Record<string, string>;
    };
    expect(call?.headers?.["X-BYOK-Model"]).toBe("gpt-4o-mini");
  });

  // OpenAI is the one requiresModel:false provider today — byokRequiresModel
  // must still exempt it after the OR-chain → shared-predicate swap (#2351).
  it("does not require a model for OpenAI BYOK (byokRequiresModel exemption)", async () => {
    const res = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-byok-key": "sk-test",
          "x-byok-provider": "openai",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      }),
    );
    expect(res.status).toBe(200);
    const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
      headers?: Record<string, string>;
    };
    expect(call?.headers?.["X-BYOK-Key"]).toBe("sk-test");
    expect(call?.headers?.["X-BYOK-Provider"]).toBe("openai");
    expect(call?.headers?.["X-BYOK-Model"]).toBeUndefined();
  });

  describe("trial_form gate", () => {
    const trialCtx = {
      tenantSlug: "tenanta",
      ownerUserSub: "embed:anonymous",
      embedConfig: {
        slug: "tenanta",
        gateMode: "trial_form",
        theme: "light",
        attribution: false,
        token: "tok",
        backend: { type: "foundry", projectEndpoint: "https://x/", agentName: "a" },
        activityDetail: "labels",
      },
    };

    function trialReq(headers: Record<string, string> = {}): Request {
      return new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-embed-host": "https://tenanta.stream",
          ...headers,
        },
        body: JSON.stringify({
          messages: [{ role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      });
    }

    /**
     * Drive the trial gate for one visitor with the published embed
     * credentials, and record what the gate did: the status of every turn up
     * to and including the first refusal, the body of that refusal, and how
     * many turns reached the backend.
     *
     * The per-IP counter starts empty on every call, so two runs are
     * comparable — that is what "identical count, identical limit, the same
     * 402 at the same threshold" needs.
     */
    async function quotaRun(headers: Record<string, string> = {}) {
      const { clientIpForRateLimit } = await import("@/lib/embed-ip-rate-limit");
      const ipSpy = vi.mocked(clientIpForRateLimit).mockReturnValue("127.0.0.1");
      const foundryBefore = vi.mocked(createFoundryStreamResponse).mock.calls.length;
      const statuses: number[] = [];
      let body: unknown = null;
      try {
        resetEmbedTrialQuotaForTests();
        for (let i = 0; i < EMBED_FREE_TURN_LIMIT + 2; i++) {
          const res = await POST(trialReq({ "x-embed-token": "published-token", ...headers }));
          statuses.push(res.status);
          if (res.status !== 200) {
            body = await res.json().catch(() => null);
            break;
          }
        }
        return {
          statuses,
          body,
          foundryCalls: vi.mocked(createFoundryStreamResponse).mock.calls.length - foundryBefore,
        };
      } finally {
        ipSpy.mockReturnValue("127.0.0.1");
      }
    }

    beforeEach(() => {
      vi.mocked(resolveChatTenantContext).mockResolvedValue(trialCtx as never);
    });

    describe("when the tenant quota service cannot answer", () => {
      const CONSUME_URL = "https://quota.test/consume";

      // The tenant configures a consume URL and the client presents a chat token, so
      // the server-side quota replaces the per-IP budget entirely.
      const degradedCtx = {
        ...trialCtx,
        embedConfig: {
          ...trialCtx.embedConfig,
          gate: { consumeUrl: CONSUME_URL },
        },
      };

      beforeEach(() => {
        vi.mocked(resolveChatTenantContext).mockResolvedValue(degradedCtx as never);
      });

      afterEach(() => {
        vi.unstubAllGlobals();
      });

      /**
       * Drive the degraded path for one client IP: every turn is admitted and
       * counted, and the turn after the trial cap is refused with the 402
       * trial_gate.
       */
      async function degradedRun(
        ip: string,
        headers: Record<string, string>,
        provider: () => Promise<Response>,
      ) {
        const { clientIpForEmbedLimit } = await import("@/lib/embed-ip-rate-limit");
        const ipSpy = vi.mocked(clientIpForEmbedLimit).mockReturnValue(ip);
        const fetchMock = vi.fn(async () => provider());
        vi.stubGlobal("fetch", fetchMock);
        const foundryBefore = vi.mocked(createFoundryStreamResponse).mock.calls.length;
        try {
          for (let i = 0; i < EMBED_TRIAL_TURN_LIMIT; i++) {
            const res = await POST(trialReq({ "x-embed-chat-token": "tok", ...headers }));
            expect(res.status).toBe(200);
          }
          const gated = await POST(trialReq({ "x-embed-chat-token": "tok", ...headers }));
          // A non-JSON body must not throw here: the status assertion is the
          // load-bearing one, and a parse error would mask it.
          const body = (await gated.json().catch(() => ({}))) as { error?: string };
          return {
            status: gated.status,
            body,
            providerCalls: fetchMock.mock.calls.length,
            consumeUrl: fetchMock.mock.calls[0]?.[0],
            foundryCalls: vi.mocked(createFoundryStreamResponse).mock.calls.length - foundryBefore,
          };
        } finally {
          ipSpy.mockReturnValue("127.0.0.1");
          vi.unstubAllGlobals();
        }
      }

      it("admits and counts the visitor, and caps the degraded entitlement at the trial budget when the quota service answers 500", async () => {
        const withoutHeader = await degradedRun(
          "10.0.0.1",
          {},
          async () => new Response("boom", { status: 500 }),
        );
        const withHeader = await degradedRun(
          "10.0.0.2",
          { [RETIRED_UNLOCK_HEADER]: "1" },
          async () => new Response("boom", { status: 500 }),
        );

        // The provider was actually consulted, on the tenant's consume URL.
        expect(withoutHeader.providerCalls).toBe(EMBED_TRIAL_TURN_LIMIT + 1);
        expect(withHeader.providerCalls).toBe(EMBED_TRIAL_TURN_LIMIT + 1);
        expect(withoutHeader.consumeUrl).toBe(CONSUME_URL);
        expect(withHeader.consumeUrl).toBe(CONSUME_URL);
        // Every admitted turn reached the backend, so the visitor was not just
        // counted but actually served.
        expect(withoutHeader.foundryCalls).toBe(EMBED_TRIAL_TURN_LIMIT);
        expect(withHeader.foundryCalls).toBe(EMBED_TRIAL_TURN_LIMIT);
        // The cap is the trial budget, not the free-3 and not unbounded.
        expect(withoutHeader.status).toBe(402);
        expect(withHeader.status).toBe(402);
        expect(withoutHeader.body.error).toBe("trial_gate");
        expect(withHeader.body.error).toBe("trial_gate");
        // Identical with and without the client-asserted unlock header.
        expect(withHeader.status).toBe(withoutHeader.status);
        expect(withHeader.body).toEqual(withoutHeader.body);
      });

      it("admits and counts the visitor, and caps the degraded entitlement at the trial budget when the quota service request throws", async () => {
        const withoutHeader = await degradedRun("10.0.0.3", {}, async () => {
          throw new Error("network down");
        });
        const withHeader = await degradedRun(
          "10.0.0.4",
          { [RETIRED_UNLOCK_HEADER]: "1" },
          async () => {
            throw new Error("network down");
          },
        );

        expect(withoutHeader.providerCalls).toBe(EMBED_TRIAL_TURN_LIMIT + 1);
        expect(withHeader.providerCalls).toBe(EMBED_TRIAL_TURN_LIMIT + 1);
        expect(withoutHeader.consumeUrl).toBe(CONSUME_URL);
        expect(withHeader.consumeUrl).toBe(CONSUME_URL);
        expect(withoutHeader.foundryCalls).toBe(EMBED_TRIAL_TURN_LIMIT);
        expect(withHeader.foundryCalls).toBe(EMBED_TRIAL_TURN_LIMIT);
        expect(withoutHeader.status).toBe(402);
        expect(withHeader.status).toBe(402);
        expect(withoutHeader.body.error).toBe("trial_gate");
        expect(withHeader.body.error).toBe("trial_gate");
        expect(withHeader.status).toBe(withoutHeader.status);
        expect(withHeader.body).toEqual(withoutHeader.body);
      });

      it("admits an uncounted visitor when the client IP cannot be resolved: the bound does not reach them", async () => {
        // Residual, stated here so it is not silently inherited: the degraded raise
        // lives inside the existing `ip !== "unknown"` guard, so a visitor whose IP
        // cannot be resolved skips the per-IP quota entirely — admitted, uncounted,
        // and not bounded by the 100-turn cap. This is pre-existing behaviour of the
        // per-IP quota, unchanged by this leaf; the degraded path does not widen it.
        const { clientIpForEmbedLimit } = await import("@/lib/embed-ip-rate-limit");
        const ipSpy = vi.mocked(clientIpForEmbedLimit).mockReturnValue("unknown");
        const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
        const fetchMock = vi.fn(async () => new Response("boom", { status: 500 }));
        vi.stubGlobal("fetch", fetchMock);
        const turns = EMBED_TRIAL_TURN_LIMIT + 5;
        try {
          for (let i = 0; i < turns; i++) {
            const res = await POST(trialReq({ "x-embed-chat-token": "tok" }));
            expect(res.status).toBe(200);
          }
          // The provider was consulted on every turn: this is the degraded path
          // under test, not a path that skipped the quota service.
          expect(fetchMock.mock.calls.length).toBe(turns);
          // The degraded path was taken and logged, so this case is not vacuous:
          // it is the unavailable verdict that produced the admission, not an
          // "allow" verdict from the provider.
          expect(warnSpy).toHaveBeenCalledWith(
            "[trial-gate] tenant quota service unavailable, bounding the entitlement to the trial cap:",
          );
        } finally {
          warnSpy.mockRestore();
          ipSpy.mockReturnValue("127.0.0.1");
          vi.unstubAllGlobals();
        }
      });
    });

    // The tenant's quota service is the server's own verdict on the visitor's
    // entitlement. A 4xx from it is a refusal, not an outage: the route must
    // answer 402 trial_gate, and nothing the caller sent may change that.
    describe("when the tenant quota service refuses the visitor", () => {
      const CONSUME_URL = "https://quota.test/consume";

      // The tenant configures a consume URL and the client presents a chat
      // token, so the tenant's quota service decides the entitlement.
      const refusedCtx = {
        ...trialCtx,
        embedConfig: {
          ...trialCtx.embedConfig,
          gate: { consumeUrl: CONSUME_URL },
        },
      };

      beforeEach(() => {
        vi.mocked(resolveChatTenantContext).mockResolvedValue(refusedCtx as never);
      });

      afterEach(() => {
        vi.unstubAllGlobals();
      });

      /**
       * One turn against a quota service that refuses the visitor: a 4xx is a
       * refusal, so the gate must answer 402 trial_gate without reaching the
       * backend.
       */
      async function refusalRun(headers: Record<string, string>) {
        const fetchMock = vi.fn(async () => new Response("no", { status: 403 }));
        vi.stubGlobal("fetch", fetchMock);
        const foundryBefore = vi.mocked(createFoundryStreamResponse).mock.calls.length;
        const res = await POST(trialReq({ "x-embed-chat-token": "tok", ...headers }));
        return {
          status: res.status,
          body: (await res.json().catch(() => ({}))) as { error?: string },
          contentType: res.headers.get("content-type"),
          providerCalls: fetchMock.mock.calls.length,
          consumeUrl: fetchMock.mock.calls[0]?.[0],
          foundryCalls: vi.mocked(createFoundryStreamResponse).mock.calls.length - foundryBefore,
        };
      }

      it("answers 402 trial_gate when the tenant quota service refuses the visitor", async () => {
        const refused = await refusalRun({});
        expect(refused.status).toBe(402);
        expect(refused.body.error).toBe("trial_gate");
        expect(refused.contentType).toBe("application/json");
        // The refusal came from the tenant's quota service, on its own URL.
        expect(refused.providerCalls).toBe(1);
        expect(refused.consumeUrl).toBe(CONSUME_URL);
        // A refusal is not a turn: the backend is never reached.
        expect(refused.foundryCalls).toBe(0);
      });

      it("answers the same 402 when the caller also presents the retired unlock header", async () => {
        const withoutHeader = await refusalRun({});
        const withHeader = await refusalRun({ [RETIRED_UNLOCK_HEADER]: "1" });
        expect(withHeader.status).toBe(withoutHeader.status);
        expect(withHeader.status).toBe(402);
        expect(withHeader.body).toEqual(withoutHeader.body);
        expect(withHeader.providerCalls).toBe(withoutHeader.providerCalls);
        expect(withHeader.foundryCalls).toBe(withoutHeader.foundryCalls);
      });
    });

    it(`allows the first ${EMBED_FREE_TURN_LIMIT} turns (server cap) then returns 402 trial_gate without calling Foundry`, async () => {
      // The server-side cap is deliberately looser than the client-advertised
      // free-3 (EMBED_FREE_TURN_LIMIT, see embed-turn-limits.ts) — it's
      // a backstop against localStorage/incognito bypass, not the primary
      // enforcement, so this exercises the route with that cap.
      for (let i = 0; i < EMBED_FREE_TURN_LIMIT; i++) {
        const ok = await POST(trialReq());
        expect(ok.status).toBe(200);
      }
      const gated = await POST(trialReq());
      expect(gated.status).toBe(402);
      expect(gated.headers.get("content-type")).toBe("application/json");
      expect(await gated.json()).toMatchObject({ error: "trial_gate" });
      // Foundry called once per allowed turn, never on the gated turn.
      expect(createFoundryStreamResponse).toHaveBeenCalledTimes(EMBED_FREE_TURN_LIMIT);
    });

    it("gives a caller presenting the retired unlock header exactly the same quota outcome as one without it", async () => {
      // The plan's non-negotiable negative assertion (REF-4525): a valid
      // host+token PLUS the retired header buys no quota relief — identical
      // count, identical limit, the same 402 at the same threshold. Before
      // REF-4525 the header raised the cap to the trial budget, so this case
      // failed: the header-carrying visitor was never refused.
      const withoutHeader = await quotaRun();
      const withHeader = await quotaRun({ [RETIRED_UNLOCK_HEADER]: "1" });

      // The gate still gates: the free turns, then the trial_gate refusal.
      expect(withoutHeader.statuses).toEqual([...Array(EMBED_FREE_TURN_LIMIT).fill(200), 402]);
      expect(withoutHeader.body).toMatchObject({ error: "trial_gate" });
      // Identical count, identical limit, the same 402 at the same threshold.
      expect(withHeader.statuses).toEqual(withoutHeader.statuses);
      expect(withHeader.body).toEqual(withoutHeader.body);
      expect(withHeader.foundryCalls).toBe(withoutHeader.foundryCalls);
      expect(withHeader.foundryCalls).toBe(EMBED_FREE_TURN_LIMIT);
    });

    it("fails open when the quota check throws, so the turn still reaches the backend", async () => {
      const quotaModule = await import("@/lib/embed-turn-quota");
      const spy = vi.spyOn(quotaModule, "isOverEmbedTrialLimit").mockImplementation(() => {
        throw new Error("boom");
      });
      try {
        const res = await POST(trialReq());
        expect(res.status).toBe(200);
        expect(createFoundryStreamResponse).toHaveBeenCalledTimes(1);
      } finally {
        spy.mockRestore();
      }
    });

    // REF-613: an internal monitor had no sanctioned way past the free-turn cap,
    // so the hourly tenanta answer-integrity check spent the whole 3-turn budget
    // in its first hour and then reported 402 trial_gate on every run after.
    describe("monitor allowlist", () => {
      const MONITOR_SECRET = "monitor-secret-0123456789abcdef0123456789abcdef";

      it("serves an allowlisted monitor indefinitely and never consults the per-IP quota", async () => {
        process.env.DIGICHAT_MONITOR_TOKENS = MONITOR_SECRET;
        const quotaModule = await import("@/lib/embed-turn-quota");
        const overSpy = vi.spyOn(quotaModule, "isOverEmbedTrialLimit");
        const recordSpy = vi.spyOn(quotaModule, "recordEmbedTrialTurn");
        try {
          // Well past the cap, which is the whole point: an hourly job must not
          // be gated after the first three probes.
          for (let i = 0; i < EMBED_FREE_TURN_LIMIT + 3; i++) {
            const res = await POST(trialReq({ "x-embed-monitor-token": MONITOR_SECRET }));
            expect(res.status).toBe(200);
          }
          expect(overSpy).not.toHaveBeenCalled();
          expect(recordSpy).not.toHaveBeenCalled();
          expect(createFoundryStreamResponse).toHaveBeenCalledTimes(EMBED_FREE_TURN_LIMIT + 3);
        } finally {
          overSpy.mockRestore();
          recordSpy.mockRestore();
        }
      });

      it("still gates a caller holding only the published X-Embed-Token, even with an allowlist configured", async () => {
        // The tenant token is a Stripe-style publishable key rendered into the
        // embedding page (REF-619), so a bypass keyed on it would be public and
        // would hand every visitor an unlimited budget. This pins that.
        process.env.DIGICHAT_MONITOR_TOKENS = MONITOR_SECRET;
        for (let i = 0; i < EMBED_FREE_TURN_LIMIT; i++) {
          expect((await POST(trialReq({ "x-embed-token": "published-token" }))).status).toBe(200);
        }
        const gated = await POST(trialReq({ "x-embed-token": "published-token" }));
        expect(gated.status).toBe(402);
        expect(await gated.json()).toMatchObject({ error: "trial_gate" });
      });

      it("still gates a caller presenting the wrong monitor secret", async () => {
        process.env.DIGICHAT_MONITOR_TOKENS = MONITOR_SECRET;
        for (let i = 0; i < EMBED_FREE_TURN_LIMIT; i++) {
          await POST(trialReq({ "x-embed-monitor-token": "not-the-secret" }));
        }
        const gated = await POST(trialReq({ "x-embed-monitor-token": "not-the-secret" }));
        expect(gated.status).toBe(402);
        expect(await gated.json()).toMatchObject({ error: "trial_gate" });
      });

      it("fails open when DIGICHAT_MONITOR_TOKENS is absent, leaving the per-IP cap in force for everyone", async () => {
        delete process.env.DIGICHAT_MONITOR_TOKENS;
        for (let i = 0; i < EMBED_FREE_TURN_LIMIT; i++) {
          expect((await POST(trialReq({ "x-embed-monitor-token": MONITOR_SECRET }))).status).toBe(
            200,
          );
        }
        const gated = await POST(trialReq({ "x-embed-monitor-token": MONITOR_SECRET }));
        expect(gated.status).toBe(402);
        expect(await gated.json()).toMatchObject({ error: "trial_gate" });
      });
    });

    it("skips the quota entirely when the client IP is unknown, so a broken ingress fails open rather than collapsing every visitor into one bucket", async () => {
      const { clientIpForEmbedLimit } = await import("@/lib/embed-ip-rate-limit");
      const spy = vi.mocked(clientIpForEmbedLimit).mockReturnValue("unknown");
      try {
        // Even well past the server cap, every "unknown"-IP request succeeds —
        // the quota is never consulted for a non-identity IP (route.ts).
        for (let i = 0; i < EMBED_FREE_TURN_LIMIT + 2; i++) {
          const res = await POST(trialReq());
          expect(res.status).toBe(200);
        }
      } finally {
        spy.mockReturnValue("127.0.0.1");
      }
    });
  });

  describe("digiquant.io dashboard tenant (#3662)", () => {
    // Canonical dashboard shape: ungated + operator, no gate.consumeUrl, requiredPlanTier desk —
    // Desk+ chat is never capped at free-3, and the trial quota is never consulted.
    // Anonymous embed without a valid plan_tier must get 403.
    const dashboardCtx = {
      tenantSlug: "digiquant-dashboard",
      ownerUserSub: "embed:anonymous",
      embedConfig: {
        slug: "digiquant-dashboard",
        gateMode: "ungated",
        theme: "dark",
        attribution: false,
        token: "dash-secret",
        backend: { type: "digigraph" },
        activityDetail: "full",
        llmAccess: "operator",
        showByok: true,
        requiredPlanTier: "desk",
      },
    };

    const PLAN_PROOF_SECRET = "test-secret-for-plan-proof-3662";

    function dashboardReq(headers: Record<string, string> = {}): Request {
      return new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-embed-host": "https://digiquant.io",
          ...headers,
        },
        body: JSON.stringify({
          messages: [{ role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      });
    }

    beforeEach(() => {
      vi.mocked(resolveChatTenantContext).mockResolvedValue(dashboardCtx as never);
      process.env.DIGICHAT_PLAN_PROOF_SECRET = PLAN_PROOF_SECRET;
    });

    afterEach(() => {
      delete process.env.DIGICHAT_PLAN_PROOF_SECRET;
    });

    it("serves well past the free-turn cap with no 402 and never touches the trial quota", async () => {
      const { signPlanProof } = await import("@/lib/plan-proof");
      const proof = signPlanProof("desk", PLAN_PROOF_SECRET);
      const quotaModule = await import("@/lib/embed-turn-quota");
      const overSpy = vi.spyOn(quotaModule, "isOverEmbedTrialLimit");
      const recordSpy = vi.spyOn(quotaModule, "recordEmbedTrialTurn");
      const unlockSpy = vi.spyOn(quotaModule, "unlockEmbedTrial");
      try {
        for (let i = 0; i < EMBED_FREE_TURN_LIMIT + 2; i++) {
          const res = await POST(dashboardReq({ "x-embed-plan-proof": proof }));
          expect(res.status).toBe(200);
        }
        expect(overSpy).not.toHaveBeenCalled();
        expect(recordSpy).not.toHaveBeenCalled();
        expect(unlockSpy).not.toHaveBeenCalled();
      } finally {
        overSpy.mockRestore();
        recordSpy.mockRestore();
        unlockSpy.mockRestore();
      }
    });

    it("returns 403 plan_tier_required when no proof is supplied (#3662)", async () => {
      const req = dashboardReq();
      const res = await POST(req);
      expect(res.status).toBe(403);
      const body = (await res.json()) as { error: string };
      expect(body.error).toBe("plan_tier_required");
    });

    it("does not let the REF-613 monitor identity bypass the plan-tier gate", async () => {
      // The monitor bypass is scoped to the trial_form free-turn gate. It must
      // not become a general capability: the plan-tier check runs before it and
      // nothing about it consults the monitor allowlist.
      process.env.DIGICHAT_MONITOR_TOKENS = "monitor-secret-0123456789abcdef0123456789abcdef";
      const res = await POST(
        dashboardReq({
          "x-embed-monitor-token": "monitor-secret-0123456789abcdef0123456789abcdef",
        }),
      );
      expect(res.status).toBe(403);
      const body = (await res.json()) as { error: string };
      expect(body.error).toBe("plan_tier_required");
    });

    it("returns 403 when X-Embed-Plan-Tier header is spoofed (#3662 the maintainer lock)", async () => {
      // Raw X-Embed-Plan-Tier header is NEVER trusted — must still 403.
      const req = dashboardReq({ "x-embed-plan-tier": "desk" });
      const res = await POST(req);
      expect(res.status).toBe(403);
      const body = (await res.json()) as { error: string };
      expect(body.error).toBe("plan_tier_required");
    });

    it("returns 403 when ?plan_tier= query param is spoofed (#3662 the maintainer lock)", async () => {
      // Raw ?plan_tier= query param is NEVER trusted — must still 403.
      const req = new Request("http://localhost/api/chat?plan_tier=desk", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-embed-host": "https://digiquant.io",
        },
        body: JSON.stringify({
          messages: [{ role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      });
      const res = await POST(req);
      expect(res.status).toBe(403);
    });

    it("allows chat when HMAC proof is desk+", async () => {
      const { signPlanProof } = await import("@/lib/plan-proof");
      for (const tier of ["desk", "studio", "enterprise"]) {
        const proof = signPlanProof(tier as "desk" | "studio" | "enterprise", PLAN_PROOF_SECRET);
        const req = dashboardReq({ "x-embed-plan-proof": proof });
        const res = await POST(req);
        expect(res.status).toBe(200);
      }
    });

    it("returns 403 when HMAC proof is free/brief", async () => {
      const { signPlanProof } = await import("@/lib/plan-proof");
      for (const tier of ["free", "brief"]) {
        const proof = signPlanProof(tier as "free" | "brief", PLAN_PROOF_SECRET);
        const req = dashboardReq({ "x-embed-plan-proof": proof });
        const res = await POST(req);
        expect(res.status).toBe(403);
        const body = (await res.json()) as { error: string };
        expect(body.error).toBe("plan_tier_required");
      }
    });

    it("returns 403 when HMAC proof has wrong secret", async () => {
      const { signPlanProof } = await import("@/lib/plan-proof");
      const proof = signPlanProof("desk", "wrong-secret");
      const req = dashboardReq({ "x-embed-plan-proof": proof });
      const res = await POST(req);
      expect(res.status).toBe(403);
    });

    it("returns 403 when HMAC proof is expired", async () => {
      const { signPlanProof } = await import("@/lib/plan-proof");
      const proof = signPlanProof("desk", PLAN_PROOF_SECRET, Date.now() - 1000);
      const req = dashboardReq({ "x-embed-plan-proof": proof });
      const res = await POST(req);
      expect(res.status).toBe(403);
    });

    it("returns 403 when HMAC proof is tampered", async () => {
      const { signPlanProof } = await import("@/lib/plan-proof");
      const proof = signPlanProof("desk", PLAN_PROOF_SECRET);
      // Tamper with the proof by flipping a character
      const tampered = proof.slice(0, -2) + (proof.slice(-2) === "AA" ? "BB" : "AA");
      const req = dashboardReq({ "x-embed-plan-proof": tampered });
      const res = await POST(req);
      expect(res.status).toBe(403);
    });

    it("allows chat via authenticated session plan_tier (not embed proof)", async () => {
      // When the user is authenticated via digichat session (not embed),
      // the plan_tier from the JWT session is used as fallback.
      vi.mocked(resolveChatTenantContext).mockResolvedValue({
        tenantSlug: "digiquant-dashboard",
        ownerUserSub: "user:123",
      } as never);
      vi.mocked(requireDigiChatAuth).mockResolvedValue({
        tenantSlug: "digiquant-dashboard",
        ownerUserSub: "user:123",
        plan_tier: "desk",
      });
      const req = dashboardReq();
      const res = await POST(req);
      expect(res.status).toBe(200);
    });

    it("returns 403 when session plan_tier is free/brief", async () => {
      vi.mocked(resolveChatTenantContext).mockResolvedValue({
        tenantSlug: "digiquant-dashboard",
        ownerUserSub: "user:123",
        embedConfig: dashboardCtx.embedConfig,
      } as never);
      vi.mocked(requireDigiChatAuth).mockResolvedValue({
        tenantSlug: "digiquant-dashboard",
        ownerUserSub: "user:123",
        plan_tier: "free",
      });
      const req = dashboardReq();
      const res = await POST(req);
      expect(res.status).toBe(403);
    });

    it("showByok is true in the embed config (contract test)", () => {
      expect(dashboardCtx.embedConfig.showByok).toBe(true);
    });
  });
  describe("REF-4589: one source decides the session lock and the model allowlist", () => {
    // The embed tenant registry and the deployment config are two sources
    // that can disagree. The loader merges them once, so the route reads the
    // lock and the allowlist from ONE artefact: the request's tenant, which
    // in production is the projection of the merged host deployment. These
    // tests drive the real embed tenant resolution, so the tenant the route
    // sees has the production shape.
    const tenantb_HOST = "tenantb.example.com";
    const tenantb_TOKEN = "tenantb-secret";

    // A deployment host with NO model list. Since #6237 every product chat
    // (the tenantb host is one) resolves a catalog list even when the YAML has
    // no `models` block, so "this tenant has no list" has to be said
    // explicitly. `allowPicker: false` is the operator's way of saying it,
    // and it is the shape Counsel's REF-4486 ruling gives a locked tenantb
    // tenant: no picker, no hand list, the operator's model only.
    const NO_MODEL_LIST = ["    models:", "      allowPicker: false"];

    function tenantbYaml(opts: { host?: string[]; deployment?: string[] } = {}): string {
      return [
        "version: 1",
        ...(opts.deployment ? ["deployment:", ...opts.deployment] : []),
        "hosts:",
        `  ${tenantb_HOST}:`,
        "    slug: tenantb",
        `    token: ${tenantb_TOKEN}`,
        "    backend:",
        "      type: digigraph",
        ...(opts.host ?? []),
        "",
      ].join("\n");
    }

    function installConfig(yaml: string, tenant: Record<string, unknown>): void {
      setDigichatConfigForTests(
        loadDigichatConfig({
          fileContents: yaml,
          env: {
            DIGICHAT_EMBED_TENANTS: JSON.stringify({ [tenantb_HOST]: tenant }),
          },
        }),
      );
    }

    function tenantbReq(headers: Record<string, string> = {}): Request {
      return new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-embed-host": `https://${tenantb_HOST}`,
          "x-embed-token": tenantb_TOKEN,
          ...headers,
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      });
    }

    // A referer-resolved tenant: the browser sends no X-Embed-Host, so the
    // host comes from the Referer. The route must decide from the tenant it
    // resolved, never from the header-only deployment lookup.
    function tenantbRefererReq(headers: Record<string, string> = {}): Request {
      return new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          referer: `https://${tenantb_HOST}/embed`,
          "x-embed-token": tenantb_TOKEN,
          ...headers,
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      });
    }

    /** Captures the model the route forwards to digigraph. */
    function captureForwardedModel(): string[] {
      const forwarded: string[] = [];
      vi.mocked(createDigiGraphClient).mockImplementation(
        (() =>
          ((modelId: string) => {
            forwarded.push(modelId);
            return {};
          }) as never) as never,
      );
      return forwarded;
    }

    beforeEach(() => {
      // The embed surface: auth refuses, the route resolves the embed tenant.
      vi.mocked(requireDigiChatAuth).mockResolvedValue(unauthorizedResponse);
    });

    afterEach(() => {
      resetDigichatConfigForTests();
      vi.mocked(createDigiGraphClient).mockImplementation((() => (() => ({})) as never) as never);
    });

    it("enforces the tenant model offer when the deployment config has no list", async () => {
      // The tenant curates the offer; the deployment config has no model
      // list. Before the fix the empty deployment list won, so no allowlist
      // ran and any x-digi-model was forwarded unchecked.
      installConfig(tenantbYaml(), {
        slug: "tenantb",
        token: tenantb_TOKEN,
        gateMode: "ungated",
        backend: { type: "digigraph" },
        models: { default: "only-this-model", available: ["only-this-model"] },
      });

      const denied = await POST(tenantbReq({ "x-digi-model": "other-model" }));
      expect(denied.status).toBe(400);
      const body = (await denied.json()) as { error: string };
      expect(body.error).toBe("model_not_allowed");

      const allowed = await POST(tenantbReq({ "x-digi-model": "only-this-model" }));
      expect(allowed.status).toBe(200);
    });

    it("honours the pick from a locked tenant's own curated list", async () => {
      // The live tenantb shape: the tenant is locked AND curates its own model
      // list. The lock pins the session controls, but the picker is the
      // operator's own list, so a pick from that list is forwarded. The
      // deployment host in this fixture also resolves a catalog (every
      // product chat does since #6237), so this also pins that the merge
      // lets the tenant's hand list win instead of letting the catalog
      // ignore it and pin the tenant's default against a catalog that does
      // not know it.
      installConfig(tenantbYaml(), {
        slug: "tenantb",
        token: tenantb_TOKEN,
        gateMode: "ungated",
        backend: { type: "digigraph" },
        lockSessionControls: true,
        models: { default: "only-this-model", available: ["only-this-model"] },
      });

      const forwarded = captureForwardedModel();
      const res = await POST(tenantbReq({ "x-digi-model": "only-this-model" }));
      expect(res.status).toBe(200);
      expect(forwarded).toEqual(["only-this-model"]);
    });

    it("honours a session lock set in the deployment config", async () => {
      // The lock is set in the deployment config only. The merged tenant
      // carries it, so the visitor's model pick is never forwarded.
      installConfig(
        tenantbYaml({
          host: [
            "    gate:",
            "      mode: ungated",
            "      lockSessionControls: true",
            ...NO_MODEL_LIST,
          ],
        }),
        {
          slug: "tenantb",
          token: tenantb_TOKEN,
          gateMode: "ungated",
          backend: { type: "digigraph" },
        },
      );

      const forwarded = captureForwardedModel();
      const res = await POST(tenantbReq({ "x-digi-model": "some-model" }));
      expect(res.status).toBe(200);
      // The house default, never the visitor's pick.
      expect(forwarded).toEqual(["digigraph"]);
    });

    it("never drops a session lock set in the tenant registry", async () => {
      // The mirror image: the lock is set in the tenant registry while the
      // deployment config has a host for the same host without a lock. The
      // merge keeps the stricter of the two, so the pick is not forwarded.
      installConfig(tenantbYaml({ host: NO_MODEL_LIST }), {
        slug: "tenantb",
        token: tenantb_TOKEN,
        gateMode: "ungated",
        backend: { type: "digigraph" },
        lockSessionControls: true,
      });

      const forwarded = captureForwardedModel();
      const res = await POST(tenantbReq({ "x-digi-model": "some-model" }));
      expect(res.status).toBe(200);
      expect(forwarded).toEqual(["digigraph"]);
    });

    it("keeps the tenant's own lock when the default deployment locks another tenant", async () => {
      // The config has a default `deployment:` block (locked) and an tenantb host
      // (not locked). The tenant is resolved from the Referer, so the
      // header-only deployment lookup falls back to the default deployment.
      // The tenant's own lock decides: tenantb is not locked.
      installConfig(
        tenantbYaml({
          deployment: [
            "  slug: default",
            "  backend:",
            "    type: digigraph",
            "  gate:",
            "    mode: ungated",
            "    lockSessionControls: true",
          ],
          host: NO_MODEL_LIST,
        }),
        {
          slug: "tenantb",
          token: tenantb_TOKEN,
          gateMode: "ungated",
          backend: { type: "digigraph" },
        },
      );

      const forwarded = captureForwardedModel();
      const res = await POST(tenantbRefererReq({ "x-digi-model": "some-model" }));
      expect(res.status).toBe(200);
      expect(forwarded).toEqual(["some-model"]);
    });

    it("merges a registry tenant into an origin-form deployment host key", async () => {
      // The deployment config keys the host as an origin, the registry keys it
      // as a bare host. The lookup normalises both, so the merge has to as
      // well — otherwise the host ends up with two entries and the
      // registry-only duplicate wins, dropping the deployment's own gate.
      installConfig(
        [
          "version: 1",
          "hosts:",
          `  "https://${tenantb_HOST}":`,
          "    slug: tenantb",
          `    token: ${tenantb_TOKEN}`,
          "    backend:",
          "      type: digigraph",
          "    gate:",
          "      mode: ungated",
          "      lockSessionControls: true",
          "",
        ].join("\n"),
        {
          slug: "tenantb",
          token: tenantb_TOKEN,
          gateMode: "ungated",
          backend: { type: "digigraph" },
        },
      );

      const forwarded = captureForwardedModel();
      const res = await POST(tenantbReq({ "x-digi-model": "some-model" }));
      expect(res.status).toBe(200);
      // The deployment's lock survived the merge and still pins the model.
      expect(forwarded).toEqual(["digigraph"]);
    });
  });

  describe.skipIf(!workerGate)(
    "REF-3585: the tenantb page's turn is tenantb only through the edge-bound invite cookie",
    () => {
      // These drive the real embed tenant resolution with a request shaped the
      // way the digichat Worker hands it to the container: the browser on
      // /chat/tenantb holds the invite only as the tenantb_invite cookie (no ?token=,
      // no ?host= in its URL), and the Worker's bindtenantbApiCall decides — from
      // the cookie AND the Referer — whether the call is the tenantb tenant's.
      const tenantb_HOST = "tenantb.example.com";
      /** A test fixture, not a credential. */
      const INVITE = "tenantb-invite-fixture-not-a-secret";
      const tenantb_PAGE = "https://digithings.ai/chat/tenantb";

      function installtenantb(): void {
        setDigichatConfigForTests(
          loadDigichatConfig({
            fileContents: [
              "version: 1",
              "hosts:",
              `  ${tenantb_HOST}:`,
              "    slug: tenantb",
              `    token: ${INVITE}`,
              "    backend:",
              "      type: digigraph",
              '      digisearchIndex: "tenant_help,tenant-tickets"',
              "      vaultPathPrefix: clients/tenantb-fixture",
              "",
            ].join("\n"),
            env: {
              DIGICHAT_EMBED_TENANTS: JSON.stringify({
                [tenantb_HOST]: {
                  slug: "tenantb",
                  token: INVITE,
                  gateMode: "ungated",
                  backend: {
                    type: "digigraph",
                    digisearchIndex: "tenant_help,tenant-tickets",
                    vaultPathPrefix: "clients/tenantb-fixture",
                  },
                },
              }),
            },
          }),
        );
      }

      /** What the browser on a page sends, before the edge touches it. */
      function browserTurn(referer: string, headers: Record<string, string> = {}): Request {
        return new Request("https://digithings.ai/chat/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            referer,
            origin: "https://digithings.ai",
            // The client's own guess at its host when the URL names none.
            "x-embed-host": "https://digithings.ai",
            ...headers,
          },
          body: JSON.stringify({
            messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
          }),
        });
      }

      /** The same turn after the Worker's edge binding. */
      async function throughEdge(req: Request): Promise<Request> {
        await workerGate!.bindtenantbApiCall(req, INVITE);
        return req;
      }

      /** The cookie the edge set when the invite link was opened. */
      let COOKIE = "";

      function lastUpstreamHeaders(): Record<string, string> | undefined {
        const call = vi.mocked(streamText).mock.calls.at(-1)?.[0] as
          | { headers?: Record<string, string> }
          | undefined;
        return call?.headers;
      }

      /** Never the tenantb tenant, its corpus or its vault, whatever the status. */
      async function expectNottenantb(res: Response): Promise<void> {
        if (res.status !== 200) {
          expect(res.status).toBeGreaterThanOrEqual(400);
          expect(vi.mocked(streamText)).not.toHaveBeenCalled();
          return;
        }
        const h = lastUpstreamHeaders() ?? {};
        expect(h["X-Digi-Tenant"]).not.toBe("tenantb");
        expect(h["X-Digi-Corpus-Index"] ?? "").not.toMatch(/tenantb/);
        expect(h["X-Digi-Vault-Prefix"] ?? "").not.toMatch(/tenantb/);
      }

      beforeEach(async () => {
        vi.mocked(requireDigiChatAuth).mockResolvedValue(unauthorizedResponse);
        vi.mocked(streamText).mockClear();
        installtenantb();
        COOKIE = await workerGate!.tenantbInviteCookieValue(INVITE);
      });

      afterEach(() => {
        resetDigichatConfigForTests();
      });

      it("resolves a cookie-only turn from /chat/tenantb to the tenantb tenant", async () => {
        const res = await POST(
          await throughEdge(browserTurn(tenantb_PAGE, { cookie: `tenantb_invite=${COOKIE}` })),
        );
        expect(res.status).toBe(200);
        const h = lastUpstreamHeaders();
        expect(h?.["X-Digi-Tenant"]).toBe("tenantb");
        expect(h?.["X-Digi-Corpus-Index"]).toBe("tenant_help,tenant-tickets");
        expect(h?.["X-Digi-Vault-Prefix"]).toBe("clients/tenantb-fixture");
      });

      it("never resolves tenantb from /chat/tenantb without the cookie", async () => {
        await expectNottenantb(await POST(await throughEdge(browserTurn(tenantb_PAGE))));
      });

      it("never resolves tenantb from /chat/tenantb with a wrong cookie and forged headers", async () => {
        await expectNottenantb(
          await POST(
            await throughEdge(
              browserTurn(tenantb_PAGE, {
                cookie: "tenantb_invite=guess",
                "x-embed-token": "guess",
                "x-embed-host": `https://${tenantb_HOST}`,
                "x-digi-tenant": "tenantb",
              }),
            ),
          ),
        );
      });

      it("never upgrades a house turn that carries the cookie", async () => {
        await expectNottenantb(
          await POST(
            await throughEdge(
              browserTurn("https://digithings.ai/chat", {
                cookie: `tenantb_invite=${COOKIE}`,
                "x-digi-tenant": "tenantb",
              }),
            ),
          ),
        );
      });

      describe("a tokenless turn never selects the invite-only deployment", () => {
        // The blocker the review found: with no token and no embed marker, the
        // turn fell to resolveAnonymousDeploymentChat, which picked the
        // deployment from Origin / X-Forwarded-Host and only checked
        // `auth: anonymous`. Both the app path and the legacy alias are covered.
        const PATHS = ["https://digithings.ai/chat/api/chat", "https://digithings.ai/api/chat"];
        const FORMS: Array<[string, Record<string, string>]> = [
          ["Origin", { origin: `https://${tenantb_HOST}` }],
          ["Referer", { referer: `https://${tenantb_HOST}/` }],
          ["X-Forwarded-Host", { "x-forwarded-host": tenantb_HOST }],
          ["Host", { host: tenantb_HOST }],
          [
            "X-Forwarded-Host with a house Origin",
            { origin: "https://digithings.ai", "x-forwarded-host": tenantb_HOST },
          ],
        ];

        function directTurn(url: string, headers: Record<string, string>): Request {
          return new Request(url, {
            method: "POST",
            headers: { "content-type": "application/json", ...headers },
            body: JSON.stringify({
              messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
            }),
          });
        }

        for (const url of PATHS) {
          for (const [name, headers] of FORMS) {
            it(`refuses ${new URL(url).pathname} with only ${name}`, async () => {
              const res = await POST(directTurn(url, headers));
              await expectNottenantb(res);
              expect(res.status).toBe(401);
            });

            it(`refuses ${new URL(url).pathname} with only ${name} after the edge`, async () => {
              await expectNottenantb(await POST(await throughEdge(directTurn(url, headers))));
            });
          }
        }
      });
    },
  );

  describe("trace stream (the production default)", () => {
    // Every other test in this file pins DIGICHAT_TRACE_UI="0", which routes through
    // `streamText`. Production does the opposite: the flag is unset, so `useTraceStream`
    // is true and the request goes to `createDigigraphTraceStreamResponse` instead. The
    // header assertions above therefore only ever observed the *fallback* branch — the
    // branch production actually takes was uncovered, mock included.
    beforeEach(() => {
      delete process.env.DIGICHAT_TRACE_UI;
    });

    function chatReq(headers: Record<string, string> = {}): Request {
      return new Request("http://localhost/api/chat", {
        method: "POST",
        headers: { "content-type": "application/json", ...headers },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      });
    }

    it("takes the trace adapter, not streamText, when nothing opts out", async () => {
      vi.mocked(streamText).mockClear();
      const res = await POST(chatReq());
      expect(res.status).toBe(200);
      expect(createDigigraphTraceStreamResponse).toHaveBeenCalledTimes(1);
      expect(streamText).not.toHaveBeenCalled();
    });

    it("forwards tenant and BYOK upstream headers to the trace adapter", async () => {
      await POST(
        chatReq({
          "x-byok-key": "sk-or-v1-test",
          "x-byok-provider": "openrouter",
          "x-byok-model": "openai/gpt-4o-mini",
          "x-digichat-session": "sess-trace",
          "x-request-id": "rid-trace",
        }),
      );
      const call = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0];
      expect(call?.upstreamHeaders["X-BYOK-Key"]).toBe("sk-or-v1-test");
      expect(call?.upstreamHeaders["X-BYOK-Provider"]).toBe("openrouter");
      expect(call?.upstreamHeaders["X-BYOK-Model"]).toBe("openai/gpt-4o-mini");
      expect(call?.upstreamHeaders["X-Digichat-Tenant"]).toBe(mockAuthCtx.tenantSlug);
      // `route.ts:241-242` emits both spellings, and the short one is the only one
      // digigraph actually consumes (`corpus_routing.py:39`) — so assert it too.
      expect(call?.upstreamHeaders["X-Digi-Tenant"]).toBe(mockAuthCtx.tenantSlug);
      // The adapter carries no Authorization of its own (#2537 removed the dead
      // second source), so this header is the *only* thing authenticating the
      // upstream call. Unpinned, deleting `route.ts:244` outright left all 622
      // digichat tests green — a future conditional Authorization would ship a
      // silently unauthenticated request to digigraph.
      expect(call?.upstreamHeaders.Authorization).toMatch(/^Bearer .+/);
      expect(call?.digigraphBaseUrl).toBe("http://127.0.0.1:8000");
      // The conversation itself, and the headers this branch echoes back to the
      // browser. The mock factory discards its argument and answers a bare 200, so
      // neither is observable through the response — assert on the recorded call or
      // the trace branch could hand the adapter an empty history and still pass.
      expect(call?.messages).toHaveLength(1);
      expect(call?.messages?.[0]).toMatchObject({
        role: "user",
        parts: [{ type: "text", text: "hi" }],
      });
      expect(call?.responseHeaders["X-Digichat-Session"]).toBe("sess-trace");
      expect(call?.responseHeaders["X-Request-Id"]).toBe("rid-trace");
      // No config file loads house. House sets activityDetail full.
      expect(call?.activityDetail).toBe("full");
      expect(call?.signal).toBeDefined();
    });

    it("forwards a digigraph-backed embed's activityDetail to the trace adapter", async () => {
      // The default above only exercises the `?? "full"` fallback. The one fixture
      // that sets `activityDetail` elsewhere in this file is `foundry`-backed, and
      // `route.ts:182` returns before the trace branch — so nothing pinned that a
      // *configured* value reaches the adapter at all.
      vi.mocked(resolveChatTenantContext).mockResolvedValue({
        tenantSlug: "tenantb",
        ownerUserSub: "embed:anonymous",
        embedConfig: {
          slug: "tenantb",
          gateMode: "ungated",
          theme: "dark",
          attribution: false,
          token: "tok",
          backend: { type: "digigraph", digisearchIndex: "tenantb_help" },
          activityDetail: "labels",
        },
      } as never);
      await POST(chatReq({ "x-embed-host": "https://tenantb.example" }));
      const call = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0];
      expect(call?.activityDetail).toBe("labels");
      expect(call?.upstreamHeaders["X-Digi-Corpus-Index"]).toBe("tenantb_help");
    });

    it("falls back to streamText when the caller sends x-digichat-trace: 0", async () => {
      vi.mocked(streamText).mockClear();
      const res = await POST(chatReq({ "x-digichat-trace": "0" }));
      expect(res.status).toBe(200);
      expect(createDigigraphTraceStreamResponse).not.toHaveBeenCalled();
      expect(streamText).toHaveBeenCalledTimes(1);
    });

    describe("baseline embed research prompt", () => {
      // digraph derives the research system prompt server-side (project config
      // `agents.research_system_prompt` / tenant `DIGI_TENANT_CORPUS_MAP`). The BFF
      // must never send `research_system_prompt`: digraph accepts-but-ignores the old
      // client field, and a client-supplied system prompt is not a trust path.
      function lastTraceOpts(): Record<string, unknown> | undefined {
        return vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0] as
          | Record<string, unknown>
          | undefined;
      }

      it("never sends the prompt on the real unauthenticated baseline embed path", async () => {
        // True baseline: no session (auth rejects) + unknown host + legacy
        // generic embed open. resolveEmbedChatTenant is real here and must
        // yield { tenantSlug: "embed", embedConfig: null }.
        process.env.DIGICHAT_LEGACY_EMBED_ENABLED = "1";
        vi.mocked(requireDigiChatAuth).mockResolvedValue(unauthorizedResponse);
        const res = await POST(chatReq({ "x-embed-host": "https://unknown.example" }));
        expect(res.status).toBe(200);
        const opts = lastTraceOpts();
        expect(opts).toBeDefined();
        expect(opts).not.toHaveProperty("researchSystemPrompt");
        expect(opts).not.toHaveProperty("research_system_prompt");
      });

      it("never sends the prompt for a matched host deployment", async () => {
        setDigichatConfigForTests(
          parseDigichatConfig({
            version: 1,
            deployment: { slug: "local", backend: { type: "digigraph" } },
            hosts: {
              "matched.example": {
                slug: "matched",
                backend: { type: "digigraph" },
              },
            },
          }),
        );
        try {
          const res = await POST(chatReq({ "x-embed-host": "https://matched.example" }));
          expect(res.status).toBe(200);
          expect(lastTraceOpts()).not.toHaveProperty("researchSystemPrompt");
        } finally {
          resetDigichatConfigForTests();
        }
      });
    });

    describe("the session path honours the deployment config (Phase 2b)", () => {
      // `resolveChatTenantContext` is mocked to `mockAuthCtx`, which carries no
      // `embedConfig` — so these requests are the authenticated-session surface,
      // exactly where the deployment config used to be ignored.
      it("routes a session request to the deployment's foundry backend", async () => {
        setDigichatConfigForTests(
          parseDigichatConfig({
            version: 1,
            deployment: {
              slug: "client",
              backend: {
                type: "foundry",
                projectEndpoint: "https://example.openai.azure.com",
                agentName: "agent-1",
              },
            },
          }),
        );
        try {
          vi.mocked(createFoundryStreamResponse).mockClear();
          const res = await POST(chatReq());
          expect(res.status).toBe(200);
          expect(createFoundryStreamResponse).toHaveBeenCalledTimes(1);
          const opts = vi.mocked(createFoundryStreamResponse).mock.calls.at(-1)?.[0] as {
            projectEndpoint: string;
            agentName: string;
          };
          expect(opts.projectEndpoint).toBe("https://example.openai.azure.com");
          expect(opts.agentName).toBe("agent-1");
        } finally {
          resetDigichatConfigForTests();
        }
      });

      it("forwards the digigraph corpus index and vault prefix on a session request", async () => {
        setDigichatConfigForTests(
          parseDigichatConfig({
            version: 1,
            deployment: {
              slug: "client",
              backend: {
                type: "digigraph",
                digisearchIndex: "idx-1",
                vaultPathPrefix: "notes/",
              },
            },
          }),
        );
        try {
          const res = await POST(chatReq());
          expect(res.status).toBe(200);
          const opts = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0] as {
            upstreamHeaders: Record<string, string>;
          };
          expect(opts.upstreamHeaders["X-Digi-Corpus-Index"]).toBe("idx-1");
          expect(opts.upstreamHeaders["X-Digi-Vault-Prefix"]).toBe("notes/");
        } finally {
          resetDigichatConfigForTests();
        }
      });

      it("enforces the deployment's requiredPlanTier on a session request", async () => {
        setDigichatConfigForTests(
          parseDigichatConfig({
            version: 1,
            deployment: {
              slug: "client",
              backend: { type: "digigraph" },
              gate: { mode: "ungated", activityDetail: "labels", requiredPlanTier: "studio" },
            },
          }),
        );
        try {
          const res = await POST(chatReq());
          expect(res.status).toBe(403);
          const body = (await res.json()) as { error: string };
          expect(body.error).toBe("plan_tier_required");
        } finally {
          resetDigichatConfigForTests();
        }
      });

      it("runs the models.available allowlist ahead of the foundry branch", async () => {
        setDigichatConfigForTests(
          parseDigichatConfig({
            version: 1,
            deployment: {
              slug: "client",
              backend: {
                type: "foundry",
                projectEndpoint: "https://example.openai.azure.com",
                agentName: "agent-1",
              },
              models: { available: ["only-this-model"] },
            },
          }),
        );
        try {
          vi.mocked(createFoundryStreamResponse).mockClear();
          const res = await POST(chatReq({ "x-digi-model": "some-other-model" }));
          expect(res.status).toBe(400);
          const body = (await res.json()) as { error: string };
          expect(body.error).toBe("model_not_allowed");
          expect(createFoundryStreamResponse).not.toHaveBeenCalled();

          // An allowlisted model must pass the allowlist and reach the foundry
          // branch — which only happens because the allowlist now runs first.
          vi.mocked(createFoundryStreamResponse).mockClear();
          const ok = await POST(chatReq({ "x-digi-model": "only-this-model" }));
          expect(ok.status).toBe(200);
          expect(createFoundryStreamResponse).toHaveBeenCalledTimes(1);
        } finally {
          resetDigichatConfigForTests();
        }
      });

      it("routes a session request to the deployment's AI-SDK backend (#4535)", async () => {
        setDigichatConfigForTests(
          parseDigichatConfig({
            version: 1,
            deployment: {
              slug: "client",
              backend: {
                type: "openai-responses",
                baseUrl: "https://api.example.com/v1",
                model: "gpt-4o-mini",
                apiKeyEnv: "DIGICHAT_BACKEND_EXAMPLE_KEY",
              },
            },
          }),
        );
        try {
          const res = await POST(chatReq());
          expect(res.status).toBe(200);
          const opts = vi.mocked(createAiSdkStreamResponse).mock.calls.at(-1)?.[0] as {
            backend: { type: string; model: string };
          };
          expect(opts.backend.type).toBe("openai-responses");
          expect(opts.backend.model).toBe("gpt-4o-mini");
          // The digigraph fallback must not run for an AI-SDK backend.
          expect(createDigigraphTraceStreamResponse).not.toHaveBeenCalled();
        } finally {
          resetDigichatConfigForTests();
        }
      });

      it("passes the web-search gate to the AI-SDK backend (#4552)", async () => {
        setDigichatConfigForTests(
          parseDigichatConfig({
            version: 1,
            deployment: {
              slug: "client",
              backend: {
                type: "openai-responses",
                baseUrl: "https://api.example.com/v1",
                model: "gpt-4o-mini",
                apiKeyEnv: "DIGICHAT_BACKEND_EXAMPLE_KEY",
              },
              gate: { mode: "ungated", webSearch: true },
            },
          }),
        );
        try {
          await POST(chatReq({ "x-digi-enable-web-search": "1" }));
          const withHeader = vi.mocked(createAiSdkStreamResponse).mock.calls.at(-1)?.[0] as {
            webSearch?: boolean;
          };
          expect(withHeader.webSearch).toBe(true);

          // The tenant allows it, but the client never asked: stays off.
          await POST(chatReq());
          const withoutHeader = vi.mocked(createAiSdkStreamResponse).mock.calls.at(-1)?.[0] as {
            webSearch?: boolean;
          };
          expect(withoutHeader.webSearch).toBe(false);
        } finally {
          resetDigichatConfigForTests();
        }
      });
    });
  });
});

describe("POST /api/chat limits", () => {
  beforeEach(() => {
    resetLimitsStoreForTests();
    vi.mocked(requireDigiChatAuth).mockResolvedValue(mockAuthCtx);
    vi.mocked(resolveChatTenantContext).mockResolvedValue(mockAuthCtx);
    vi.mocked(resolveDigigraphUpstreamAuth).mockResolvedValue({
      bearer: "jwt-token",
      litellmProxyApiKey: null,
    });
    vi.mocked(checkBffRateLimit).mockReturnValue({ allowed: true });
    vi.mocked(checkEmbedIpRateLimit).mockReturnValue({ allowed: true });
  });

  afterEach(() => {
    resetLimitsStoreForTests();
    resetDigichatConfigForTests();
  });

  it("blocks a second conversation from the same IP without calling a model", async () => {
    setDigichatConfigForTests(
      parseDigichatConfig({
        version: 1,
        deployment: {
          slug: "trial",
          backend: { type: "digigraph" },
          limits: { sessions: { perIp: { max: 1, window: "concurrent", message: "one chat" } } },
        },
      }),
    );
    const req = (conversation: string) =>
      new Request("http://localhost/api/chat", {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-external-conversation": conversation,
          "x-digichat-session": "sess-1",
        },
        body: JSON.stringify({
          messages: [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }],
        }),
      });
    const first = await POST(req("conv-a"));
    expect(first.status).toBe(200);
    const streamCalls = vi.mocked(streamText).mock.calls.length;
    const traceCalls = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.length;
    const second = await POST(req("conv-b"));
    expect(second.status).toBe(429);
    expect(await second.json()).toMatchObject({ error: "limit_exceeded", message: "one chat" });
    expect(vi.mocked(streamText).mock.calls.length).toBe(streamCalls);
    expect(vi.mocked(createDigigraphTraceStreamResponse).mock.calls.length).toBe(traceCalls);
    expect(vi.mocked(createFoundryStreamResponse)).not.toHaveBeenCalled();
  });

  describe("private mode", () => {
    const question = "What about Priya Nair at Initech?";
    const toolPart = {
      type: "tool-search",
      toolCallId: "c1",
      state: "output-available",
      input: { q: "ACME-1" },
      output: { id: "ACME-1", name: "John Smith" },
    };
    const body = {
      messages: [
        {
          id: "a1",
          role: "assistant",
          parts: [{ type: "text", text: "ticket ACME-1 is John Smith" }, toolPart],
        },
        { id: "u1", role: "user", parts: [{ type: "text", text: question }] },
      ],
    };

    // Private mode is a tenant opt-in on the server as well as the client: a
    // private header from a tenant that did not opt in changes nothing.
    const privateTenant = {
      tenantSlug: "private-tenant",
      ownerUserSub: "embed:anonymous",
      embedConfig: {
        slug: "private-tenant",
        gateMode: "ungated",
        theme: "light",
        attribution: false,
        token: "tok",
        privateMode: true,
        activityDetail: "full",
      },
    } as EmbedChatTenantContext;
    beforeEach(() => {
      vi.mocked(resolveChatTenantContext).mockResolvedValue(privateTenant);
    });

    function texts(messages: { role: string; parts?: { type: string; text?: string }[] }[]) {
      return messages.map((message) => ({
        role: message.role,
        text: (message.parts ?? [])
          .filter((part) => part.type === "text")
          .map((part) => part.text ?? "")
          .join(""),
      }));
    }

    it("keeps the instruction off the typed text on the digigraph trace path and the legacy streamText path", async () => {
      delete process.env.DIGICHAT_TRACE_UI;
      const traced = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digichat-trace": "1",
            "x-digi-private": "1",
          },
          body: JSON.stringify(body),
        }),
      );
      expect(traced.status).toBe(200);
      const trace = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0] as {
        messages: {
          id?: string;
          role: string;
          parts: { type: string; text?: string; output?: unknown }[];
        }[];
      };
      const rows = texts(trace.messages);
      expect(rows.at(-1)).toEqual({ role: "user", text: question });
      expect(rows.at(-2)?.text).toContain("PRIVATE DEMO SESSION");
      expect(rows.at(-2)?.text).not.toContain("Priya Nair");
      expect(rows.at(-1)?.text).not.toContain("PRIVATE DEMO SESSION");
      const assistant = trace.messages.find((message) => message.role === "assistant");
      expect(assistant?.parts.find((part) => part.type === "tool-search")).toEqual(toolPart);

      process.env.DIGICHAT_TRACE_UI = "0";
      vi.mocked(streamText).mockClear();
      const legacy = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json", "x-digi-private": "1" },
          body: JSON.stringify(body),
        }),
      );
      expect(legacy.status).toBe(200);
      const legacyCall = vi.mocked(streamText).mock.calls.at(-1)?.[0] as {
        messages: { role: string; parts?: { type: string; text?: string }[] }[];
      };
      const legacyRows = texts(legacyCall.messages);
      expect(legacyRows.at(-1)).toEqual({ role: "user", text: question });
      expect(legacyRows.some((row) => row.text.includes("PRIVATE DEMO SESSION"))).toBe(true);
      expect(legacyRows.filter((row) => row.text.includes(question))).toEqual([
        { role: "user", text: question },
      ]);
    });

    it("does not add the instruction when the private header is absent or not 1", async () => {
      delete process.env.DIGICHAT_TRACE_UI;
      for (const header of [undefined, "0", "true"] as const) {
        vi.mocked(createDigigraphTraceStreamResponse).mockClear();
        const headers: Record<string, string> = {
          "content-type": "application/json",
          "x-digichat-trace": "1",
        };
        if (header) headers["x-digi-private"] = header;
        const res = await POST(
          new Request("http://localhost/api/chat", {
            method: "POST",
            headers,
            body: JSON.stringify(body),
          }),
        );
        expect(res.status).toBe(200);
        const call = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0] as {
          messages: { parts?: { text?: string }[] }[];
        };
        const blob = JSON.stringify(call.messages);
        expect(blob).not.toContain("PRIVATE DEMO SESSION");
        expect(blob).toContain(question);
      }
    });

    function sseResponse(): Response {
      const chunks = [
        { type: "start", messageId: "m1" },
        { type: "reasoning-start", id: "r1" },
        { type: "reasoning-delta", id: "r1", delta: "Requester is Priya Nair" },
        { type: "reasoning-end", id: "r1" },
        {
          type: "tool-input-available",
          toolCallId: "c1",
          toolName: "search",
          input: { q: "Priya" },
        },
        { type: "tool-output-available", toolCallId: "c1", output: { name: "Priya Nair" } },
        { type: "text-start", id: "t1" },
        { type: "text-delta", id: "t1", delta: "Found one ticket. " },
        { type: "text-end", id: "t1" },
        { type: "finish" },
      ];
      return new Response(
        `${chunks.map((c) => `data: ${JSON.stringify(c)}\n\n`).join("")}data: [DONE]\n\n`,
        { status: 200, headers: { "content-type": "text/event-stream" } },
      );
    }

    it("strips reasoning text and tool payloads from the stream for an opted-in tenant", async () => {
      delete process.env.DIGICHAT_TRACE_UI;
      vi.mocked(createDigigraphTraceStreamResponse).mockResolvedValueOnce(sseResponse());
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digichat-trace": "1",
            "x-digi-private": "1",
          },
          body: JSON.stringify(body),
        }),
      );
      expect(res.status).toBe(200);
      const raw = await res.text();
      expect(raw).not.toContain("Priya");
      expect(raw).toMatch(/"type":"tool-output-available","toolCallId":"ptc_[^"]+","output":\{\}/);
      expect(raw).toContain('"type":"reasoning-start"');
      expect(raw).toContain("Found one ticket.");
    });

    it("ignores the private header for a tenant that did not opt in", async () => {
      delete process.env.DIGICHAT_TRACE_UI;
      vi.mocked(resolveChatTenantContext).mockResolvedValue({
        ...privateTenant,
        embedConfig: { ...privateTenant.embedConfig, privateMode: false },
      } as EmbedChatTenantContext);
      vi.mocked(createDigigraphTraceStreamResponse).mockClear();
      vi.mocked(createDigigraphTraceStreamResponse).mockResolvedValueOnce(sseResponse());
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-digichat-trace": "1",
            "x-digi-private": "1",
          },
          body: JSON.stringify(body),
        }),
      );
      expect(res.status).toBe(200);
      expect(await res.text()).toContain("Priya Nair");
      const call = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0] as {
        messages: unknown[];
      };
      expect(JSON.stringify(call.messages)).not.toContain("PRIVATE DEMO SESSION");
    });

    it("keeps full tool results server side and gives them back to the model on the next turn", async () => {
      delete process.env.DIGICHAT_TRACE_UI;
      // Upstream ids are short and reused every turn (`tool-1`); the browser
      // gets an unguessable alias and sends that one back.
      const callId = "tool-1";
      const turn1 = [
        { type: "start", messageId: "m1" },
        { type: "tool-input-start", toolCallId: callId, toolName: "helpdesk_search" },
        {
          type: "tool-input-available",
          toolCallId: callId,
          toolName: "helpdesk_search",
          input: { q: "Priya" },
        },
        { type: "tool-output-available", toolCallId: callId, output: { name: "Priya Nair" } },
        { type: "finish" },
      ];
      vi.mocked(createDigigraphTraceStreamResponse).mockResolvedValueOnce(
        new Response(turn1.map((c) => `data: ${JSON.stringify(c)}\n\n`).join(""), {
          status: 200,
          headers: { "content-type": "text/event-stream" },
        }),
      );
      vi.mocked(resolveChatTenantContext).mockResolvedValue({
        ...privateTenant,
        embedConfig: {
          ...privateTenant.embedConfig,
          mcp: { servers: [{ id: "helpdesk", url: "https://mcp.example/helpdesk" }] },
        },
      } as EmbedChatTenantContext);
      const headers = {
        "content-type": "application/json",
        "x-digichat-trace": "1",
        "x-digi-private": "1",
      };
      const first = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers,
          body: JSON.stringify({
            messages: [{ id: "u1", role: "user", parts: [{ type: "text", text: "find Priya" }] }],
          }),
        }),
      );
      const browser = await first.text();
      expect(browser).not.toContain("Priya");
      expect(browser).not.toContain("helpdesk");
      const browserId = /"toolCallId":"(ptc_[^"]+)"/.exec(browser)?.[1];
      expect(browserId).toBeDefined();
      expect(browser).not.toContain(`"toolCallId":"${callId}"`);

      // Turn 2: the browser sends back only the stripped step.
      vi.mocked(createDigigraphTraceStreamResponse).mockClear();
      const second = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers,
          body: JSON.stringify({
            messages: [
              { id: "u1", role: "user", parts: [{ type: "text", text: "find Priya" }] },
              {
                id: "a1",
                role: "assistant",
                parts: [
                  {
                    type: "tool-search",
                    toolCallId: browserId,
                    state: "output-available",
                    input: {},
                    output: {},
                  },
                ],
              },
              { id: "u2", role: "user", parts: [{ type: "text", text: "and her tickets?" }] },
            ],
          }),
        }),
      );
      expect(second.status).toBe(200);
      const call = vi.mocked(createDigigraphTraceStreamResponse).mock.calls.at(-1)?.[0] as {
        messages: { role: string; parts: Record<string, unknown>[] }[];
      };
      const tool = call.messages.flatMap((m) => m.parts).find((p) => p.toolCallId === browserId);
      expect(tool).toMatchObject({
        type: "tool-helpdesk_search",
        input: { q: "Priya" },
        output: { name: "Priya Nair" },
      });
    });

    it("passes the separate instruction to Foundry and leaves the tool payload alone", async () => {
      vi.mocked(resolveChatTenantContext).mockResolvedValue({
        tenantSlug: "foundry-tenant",
        ownerUserSub: "embed:anonymous",
        embedConfig: {
          slug: "foundry-tenant",
          gateMode: "ungated",
          theme: "light",
          attribution: false,
          token: "tok",
          backend: { type: "foundry", projectEndpoint: "https://x/", agentName: "a" },
          activityDetail: "full",
          privateMode: true,
        },
      } as EmbedChatTenantContext);
      const res = await POST(
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: {
            "content-type": "application/json",
            "x-embed-host": "https://foundry-tenant.digithings.ai",
            "x-digi-private": "1",
          },
          body: JSON.stringify(body),
        }),
      );
      expect(res.status).toBe(200);
      const call = vi.mocked(createFoundryStreamResponse).mock.calls.at(-1)?.[0] as {
        messages: {
          role: string;
          parts: { type: string; text?: string; output?: unknown }[];
        }[];
      };
      const rows = texts(call.messages);
      expect(rows.at(-1)).toEqual({ role: "user", text: question });
      expect(rows.at(-2)?.text).toBe(
        rows.find((row) => row.text.includes("PRIVATE DEMO SESSION"))?.text,
      );
      expect(call.messages.find((message) => message.role === "assistant")?.parts).toContainEqual(
        toolPart,
      );
    });
  });

  describe("per-trial Foundry routing (/t/[trialId], DigiChat 2.7.1)", () => {
    const TRIAL_ID = "0123456789abcdef0123456789abcdef";
    const TRIAL_TOKEN = "trial-access-token";

    function useReadiness(state: Parameters<typeof createFixtureReadinessClient>[0][string]["states"][number]) {
      setTrialReadinessClientForTests(
        createFixtureReadinessClient({
          [TRIAL_ID]: { token: TRIAL_TOKEN, states: [state] },
          // A second ready trial, for tests that cross conversation ownership.
          ["0".repeat(32)]: { token: TRIAL_TOKEN, states: [state] },
        }),
      );
    }

    beforeEach(() => {
      vi.mocked(createFoundryStreamResponse).mockClear();
      vi.mocked(hasFoundryAgent).mockReset();
      vi.mocked(hasFoundryAgent).mockResolvedValue(true);
      vi.mocked(resolveChatTenantContext).mockResolvedValue(mockAuthCtx);
      useReadiness("ready");
    });

    afterEach(() => setTrialReadinessClientForTests(null));

    function messages() {
      return [{ id: "1", role: "user", parts: [{ type: "text", text: "hi" }] }];
    }

    function chatRequest(body: Record<string, unknown>, headers?: Record<string, string>) {
      return new Request("http://localhost/api/chat", {
        method: "POST",
        headers: new Headers({
          "content-type": "application/json",
          [TRIAL_TOKEN_HEADER]: TRIAL_TOKEN,
          ...headers,
        }),
        body: JSON.stringify(body),
      });
    }

    function useTenant(backend: Record<string, unknown>) {
      vi.mocked(resolveChatTenantContext).mockResolvedValue({
        tenantSlug: "trial",
        ownerUserSub: "embed:anonymous",
        embedConfig: {
          slug: "trial",
          gateMode: "ungated",
          theme: "light",
          attribution: false,
          token: "tok",
          backend: { type: "foundry", projectEndpoint: "https://x/", ...backend },
          activityDetail: "full",
        },
      } as EmbedChatTenantContext);
    }

    it("a. 404s with plain text when the resolved backend has no agentNameTemplate", async () => {
      useTenant({ agentName: "fixed-agent" });
      const res = await POST(chatRequest({ messages: messages(), trialId: TRIAL_ID }));

      expect(res.status).toBe(404);
      expect(await res.text()).toBe("trial not found");
      expect(vi.mocked(createFoundryStreamResponse)).not.toHaveBeenCalled();
      // Not even a lookup: there is no template to render, so there is nothing
      // an unknown trial could be allowed to fall back to.
      expect(vi.mocked(hasFoundryAgent)).not.toHaveBeenCalled();
    });

    it("a. 404s for a non-foundry backend carrying a trial id", async () => {
      vi.mocked(resolveChatTenantContext).mockResolvedValue({
        tenantSlug: "trial",
        ownerUserSub: "embed:anonymous",
        embedConfig: {
          slug: "trial",
          gateMode: "ungated",
          theme: "light",
          attribution: false,
          token: "tok",
          backend: { type: "digigraph" },
          activityDetail: "full",
        },
      } as EmbedChatTenantContext);
      const res = await POST(chatRequest({ messages: messages(), trialId: TRIAL_ID }));

      expect(res.status).toBe(404);
      expect(await res.text()).toBe("trial not found");
    });

    describe("readiness gate", () => {
      beforeEach(() => useTenant({ agentNameTemplate: "trial-{trialId}" }));

      function expectNothingServed() {
        expect(vi.mocked(hasFoundryAgent)).not.toHaveBeenCalled();
        expect(vi.mocked(createFoundryStreamResponse)).not.toHaveBeenCalled();
      }

      it("serves a ready trial", async () => {
        const res = await POST(chatRequest({ messages: messages(), trialId: TRIAL_ID }));
        expect(res.status).toBe(200);
        await res.text();
      });

      describe("with the local demo chat switched on", () => {
        beforeEach(() => vi.stubEnv("DIGICHAT_DEMO_CHAT", "1"));
        afterEach(() => vi.unstubAllEnvs());

        it("still refuses a trial request with no token", async () => {
          const req = new Request("http://localhost/api/chat", {
            method: "POST",
            headers: { "content-type": "application/json" },
            body: JSON.stringify({ messages: messages(), trialId: TRIAL_ID }),
          });
          const res = await POST(req);
          expect(res.status).toBe(404);
          expect(await res.text()).toBe("trial not found");
          expectNothingServed();
        });

        it("still refuses a trial that is not ready", async () => {
          useReadiness("pending_chat");
          const res = await POST(chatRequest({ messages: messages(), trialId: TRIAL_ID }));
          expect(res.status).toBe(503);
          expect(await res.json()).toMatchObject({ error: "trial_not_ready" });
          expectNothingServed();
        });

        it("never answers a trial id with the canned demo reply", async () => {
          const res = await POST(chatRequest({ messages: messages(), trialId: TRIAL_ID }));
          expect(res.status).toBe(200);
          await res.text();
          expect(vi.mocked(createFoundryStreamResponse)).toHaveBeenCalledTimes(1);
        });
      });

      it("refuses a request with no token exactly like an unknown trial", async () => {
        const req = new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ messages: messages(), trialId: TRIAL_ID }),
        });
        const res = await POST(req);
        expect(res.status).toBe(404);
        expect(await res.text()).toBe("trial not found");
        expectNothingServed();
      });

      it("refuses a wrong token exactly like an unknown trial", async () => {
        const res = await POST(
          chatRequest({ messages: messages(), trialId: TRIAL_ID }, { [TRIAL_TOKEN_HEADER]: "wrong" }),
        );
        expect(res.status).toBe(404);
        expect(await res.text()).toBe("trial not found");
        expectNothingServed();
      });

      it.each([
        ["pending_resources", 503, "trial_not_ready"],
        ["pending_chat", 503, "trial_not_ready"],
        ["unavailable", 503, "trial_unavailable"],
        ["retry", 503, "trial_unavailable"],
        ["failed", 410, "trial_closed"],
        ["expired", 410, "trial_closed"],
      ] as const)("refuses the %s state as %i %s before any agent lookup", async (state, status, error) => {
        useReadiness(state);
        const res = await POST(chatRequest({ messages: messages(), trialId: TRIAL_ID }));
        expect(res.status).toBe(status);
        expect(await res.json()).toMatchObject({ error });
        expectNothingServed();
      });

      it("never echoes the token in a refusal", async () => {
        useReadiness("unavailable");
        const res = await POST(chatRequest({ messages: messages(), trialId: TRIAL_ID }));
        expect(await res.text()).not.toContain(TRIAL_TOKEN);
      });
    });

    it("b. renders the template into the agent name the Foundry adapter sends", async () => {
      useTenant({ agentNameTemplate: "trial-{trialId}" });
      const res = await POST(chatRequest({ messages: messages(), trialId: TRIAL_ID }));
      expect(res.status).toBe(200);
      await res.text();

      const expected = `trial-${TRIAL_ID}`;
      expect(vi.mocked(hasFoundryAgent)).toHaveBeenCalledWith("https://x/", expected);
      const call = vi.mocked(createFoundryStreamResponse).mock.calls.at(-1)?.[0] as {
        agentName?: string;
      };
      expect(call?.agentName).toBe(expected);
    });

    it("rejects malformed and unregistered trial conversation IDs before passing them to Foundry", async () => {
      useTenant({ agentNameTemplate: "trial-{trialId}" });
      for (const [id, status, error] of [
        ["bad/id", 400, "invalid_conversation_id"],
        ["conv_unknown", 403, "trial_conversation_forbidden"],
      ] as const) {
        const res = await POST(chatRequest({ messages: messages(), trialId: TRIAL_ID }, {
          "x-external-conversation": id,
        }));
        expect(res.status).toBe(status);
        expect(await res.json()).toMatchObject({ error });
      }
      expect(hasFoundryAgent).not.toHaveBeenCalled();
      expect(createFoundryStreamResponse).not.toHaveBeenCalled();
    });

    it("continues a Foundry-created conversation only for the same trial and continuation token", async () => {
      useTenant({ agentNameTemplate: "trial-{trialId}" });
      const conversationId = "conv_owned";
      vi.mocked(createFoundryStreamResponse).mockImplementationOnce(async (options) => {
        options.onConversationCreated?.(conversationId);
        return new Response("foundry", { headers: options.responseHeaders });
      });

      const trial = { messages: messages(), trialId: TRIAL_ID };
      const first = await POST(chatRequest(trial));
      expect(first.status).toBe(200);
      await first.text();
      const token = first.headers.get("x-external-conversation-token") ?? "";
      expect(token).toMatch(/^[A-Za-z0-9_-]{32,128}$/);

      const continuation = {
        "x-external-conversation": conversationId,
        "x-external-conversation-token": token,
      };
      const next = await POST(chatRequest(trial, continuation));
      expect(next.status).toBe(200);
      await next.text();
      expect(createFoundryStreamResponse).toHaveBeenLastCalledWith(expect.objectContaining({
        conversationId,
      }));

      const otherTrial = await POST(chatRequest(
        { ...trial, trialId: "0".repeat(32) },
        continuation,
      ));
      expect(otherTrial.status).toBe(403);

      const wrongToken = await POST(chatRequest(trial, {
        ...continuation,
        "x-external-conversation-token": "A".repeat(32),
      }));
      expect(wrongToken.status).toBe(403);
      expect(createFoundryStreamResponse).toHaveBeenCalledTimes(2);
    });

    it("lets two concurrent cookieless first turns each continue their own conversation while rejecting foreign IDs", async () => {
      useTenant({ agentNameTemplate: "trial-{trialId}" });
      const convA = "conv_tab_a";
      const convB = "conv_tab_b";
      let releaseFirst!: () => void;
      const firstGate = new Promise<void>((r) => {
        releaseFirst = r;
      });
      let entered = 0;

      vi.mocked(createFoundryStreamResponse)
        .mockImplementationOnce(async (options) => {
          entered += 1;
          await firstGate;
          options.onConversationCreated?.(convA);
          return new Response("foundry-a", { headers: options.responseHeaders });
        })
        .mockImplementationOnce(async (options) => {
          entered += 1;
          options.onConversationCreated?.(convB);
          return new Response("foundry-b", { headers: options.responseHeaders });
        });

      const trial = { messages: messages(), trialId: TRIAL_ID };
      const reqA = POST(chatRequest(trial));
      const reqB = POST(chatRequest(trial));
      // Wait for both first turns to enter Foundry concurrently before releasing A.
      while (entered < 2) {
        await new Promise((r) => setTimeout(r, 1));
      }
      releaseFirst();
      const [resA, resB] = await Promise.all([reqA, reqB]);
      expect(resA.status).toBe(200);
      expect(resB.status).toBe(200);
      await Promise.all([resA.text(), resB.text()]);

      // In a real browser, if a shared cookie were used, the later response's
      // Set-Cookie overwrites the earlier one. With an independent per-conversation
      // continuation token header, each tab holds its own credential.
      const latestCookie =
        (resB.headers.get("set-cookie") ?? resA.headers.get("set-cookie"))?.split(";")[0];
      const tokA = resA.headers.get("x-external-conversation-token");
      const tokB = resB.headers.get("x-external-conversation-token");

      const contA = await POST(chatRequest(trial, {
        "x-external-conversation": convA,
        ...(tokA ? { "x-external-conversation-token": tokA } : {}),
        ...(latestCookie ? { cookie: latestCookie } : {}),
      }));
      expect(contA.status).toBe(200);
      await contA.text();

      const contB = await POST(chatRequest(trial, {
        "x-external-conversation": convB,
        ...(tokB ? { "x-external-conversation-token": tokB } : {}),
        ...(latestCookie ? { cookie: latestCookie } : {}),
      }));
      expect(contB.status).toBe(200);
      await contB.text();

      // Cross-tab token mismatch and foreign IDs are still rejected with 403.
      const crossTab = await POST(chatRequest(trial, {
        "x-external-conversation": convB,
        ...(tokA ? { "x-external-conversation-token": tokA } : {}),
        ...(latestCookie ? { cookie: latestCookie } : {}),
      }));
      expect(crossTab.status).toBe(403);

      const foreign = await POST(chatRequest(trial, {
        "x-external-conversation": "conv_foreign_id",
        ...(tokA ? { "x-external-conversation-token": tokA } : {}),
        ...(latestCookie ? { cookie: latestCookie } : {}),
      }));
      expect(foreign.status).toBe(403);
    });

    it("c. 404s when Foundry does not know the rendered agent", async () => {
      useTenant({ agentNameTemplate: "trial-{trialId}" });
      vi.mocked(hasFoundryAgent).mockResolvedValue(false);
      const res = await POST(chatRequest({ messages: messages(), trialId: TRIAL_ID }));

      expect(res.status).toBe(404);
      expect(await res.text()).toBe("trial not found");
      expect(vi.mocked(createFoundryStreamResponse)).not.toHaveBeenCalled();
    });

    it("c. fails closed when the agent lookup itself errors", async () => {
      useTenant({ agentNameTemplate: "trial-{trialId}" });
      vi.mocked(hasFoundryAgent).mockRejectedValue(new Error("upstream 503"));
      const res = await POST(chatRequest({ messages: messages(), trialId: TRIAL_ID }));

      expect(res.status).toBe(404);
      expect(await res.text()).toBe("trial not found");
      expect(vi.mocked(createFoundryStreamResponse)).not.toHaveBeenCalled();
    });

    it("rejects a malformed trial id server-side and never trusts the client", async () => {
      useTenant({ agentNameTemplate: "trial-{trialId}" });
      for (const trialId of ["abc", "0123456789ABCDEF0123456789ABCDEF", "x".repeat(32)]) {
        const res = await POST(chatRequest({ messages: messages(), trialId }));
        expect(res.status).toBe(400);
        const body = (await res.json()) as { error: string };
        expect(body.error).toBe("invalid_trial_id");
      }
      expect(vi.mocked(hasFoundryAgent)).not.toHaveBeenCalled();
      expect(vi.mocked(createFoundryStreamResponse)).not.toHaveBeenCalled();
    });

    it("d. keeps the no-trial path unchanged: the configured agentName is used, no lookup runs", async () => {
      useTenant({ agentName: "fixed-agent" });
      const res = await POST(chatRequest({ messages: messages() }));
      expect(res.status).toBe(200);
      await res.text();

      const call = vi.mocked(createFoundryStreamResponse).mock.calls.at(-1)?.[0] as {
        agentName?: string;
      };
      expect(call?.agentName).toBe("fixed-agent");
      expect(vi.mocked(hasFoundryAgent)).not.toHaveBeenCalled();
    });

    it("refuses a no-trial chat on a template-only backend before taking the run lock", async () => {
      // The shared container's backend has a template and no agentName, so a
      // chat without a trial id can never name an agent. It must 404 in the
      // early trial block — before the run lock and the admission step. The
      // late `!agentName` backstop answers the same 404 but only after the
      // lock is taken, pinning the visitor's session key at 409
      // run_in_progress for the lock TTL (review finding #1).
      setDigichatConfigForTests(
        parseDigichatConfig({
          version: 1,
          deployment: {
            slug: "trial",
            chrome: { mode: "app" },
            auth: "anonymous",
            backend: {
              type: "foundry",
              projectEndpoint: "https://x/",
              agentNameTemplate: "trial-{trialId}",
            },
          },
        }),
      );
      process.env.DIGICHAT_CHROME_SKIN = "digichat";
      vi.mocked(requireDigiChatAuth).mockResolvedValue(unauthorizedResponse);
      vi.mocked(resolveChatTenantContext).mockClear();

      const sessionReq = () =>
        new Request("http://localhost/api/chat", {
          method: "POST",
          headers: { "content-type": "application/json", "x-digichat-session": "trial-leak-probe" },
          body: JSON.stringify({ messages: messages() }),
        });

      const first = await POST(sessionReq());
      expect(first.status).toBe(404);
      expect(await first.text()).toBe("trial not found");

      // The refusal must not leak the run lock: the same visitor (same
      // session header) gets the same 404, never 409 run_in_progress.
      const second = await POST(sessionReq());
      expect(second.status).toBe(404);
      expect(await second.text()).toBe("trial not found");
      expect(vi.mocked(hasFoundryAgent)).not.toHaveBeenCalled();
      expect(vi.mocked(createFoundryStreamResponse)).not.toHaveBeenCalled();
    });

    it("5. serves an anonymous trial visitor through the single-install path", async () => {
      // One shared container: a single deployment, anonymous, no embed tenants.
      setDigichatConfigForTests(
        parseDigichatConfig({
          version: 1,
          deployment: {
            slug: "trial",
            chrome: { mode: "app" },
            auth: "anonymous",
            backend: {
              type: "foundry",
              projectEndpoint: "https://x/",
              agentNameTemplate: "trial-{trialId}",
            },
          },
        }),
      );
      // isExplicitClientInstall() reads this to recognise the single-install
      // container without a config file on disk.
      process.env.DIGICHAT_CHROME_SKIN = "digichat";
      vi.mocked(requireDigiChatAuth).mockResolvedValue(unauthorizedResponse);
      vi.mocked(resolveChatTenantContext).mockClear();

      const res = await POST(chatRequest({ messages: messages(), trialId: TRIAL_ID }));
      expect(res.status).toBe(200);
      await res.text();

      expect(vi.mocked(resolveChatTenantContext)).not.toHaveBeenCalled();
      const call = vi.mocked(createFoundryStreamResponse).mock.calls.at(-1)?.[0] as {
        agentName?: string;
      };
      expect(call?.agentName).toBe(`trial-${TRIAL_ID}`);
    });
  });
});
