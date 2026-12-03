import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { version as packageVersion } from "../../../../package.json";
import { GET } from "./route";

vi.mock("@/db", () => ({
  getDb: vi.fn(),
}));

vi.mock("@/lib/ecosystem", () => ({
  getEcosystemEndpoints: vi.fn(),
}));

import { getDb } from "@/db";
import { getEcosystemEndpoints } from "@/lib/ecosystem";

describe("GET /api/health", () => {
  beforeEach(() => {
    vi.mocked(getEcosystemEndpoints).mockResolvedValue({
      digigraphUrl: "http://127.0.0.1:8000",
      digiquantUrl: "http://127.0.0.1:8001",
      digitraceUrl: "http://127.0.0.1:8003",
      digisearchUrl: "",
    });
    vi.mocked(getDb).mockReturnValue(null);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: true, status: 200 })
    );
    // Treat unset/blank the same so a developer shell DIGICHAT_VERSION cannot
    // leak into fallback assertions.
    vi.stubEnv("DIGICHAT_VERSION", "");
  });

  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("returns 200 when upstream health checks pass", async () => {
    const res = await GET();
    expect(res.status).toBe(200);
    const body = await res.json();
    expect(body.ok).toBe(true);
    expect(body.checks.service).toBe("ok");
  });

  it("returns 503 when an upstream is unreachable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new Error("connection refused"))
    );
    const res = await GET();
    expect(res.status).toBe(503);
    const body = await res.json();
    expect(body.ok).toBe(false);
  });

  it("skips digraph/digiquant/digitrace checks and stays healthy when they're not in DIGICHAT_ENABLED_SERVICES (foundry-only / services-disabled deploy)", async () => {
    // "" falls back to the all-enabled default in capabilities.ts (raw || fallback),
    // so a non-matching placeholder is what actually disables every service.
    vi.stubEnv("DIGICHAT_ENABLED_SERVICES", "none");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new Error("connection refused"))
    );
    const res = await GET();
    expect(res.status).toBe(200);
    const body = await res.json();
    expect(body.ok).toBe(true);
    expect(body.checks.digraph).toBeUndefined();
    expect(body.checks.digiquant).toBeUndefined();
    expect(body.checks.digitrace).toBeUndefined();
  });

  it("still requires digraph/digiquant/digitrace when they are in DIGICHAT_ENABLED_SERVICES", async () => {
    vi.stubEnv("DIGICHAT_ENABLED_SERVICES", "digigraph,digiquant,digitrace");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new Error("connection refused"))
    );
    const res = await GET();
    expect(res.status).toBe(503);
    const body = await res.json();
    expect(body.ok).toBe(false);
    expect(body.checks.digraph).toBe("unreachable");
  });

  it("returns DIGICHAT_VERSION when that env is set", async () => {
    vi.stubEnv("DIGICHAT_VERSION", "9.9.9");
    const res = await GET();
    const body = await res.json();
    expect(body.version).toBe("9.9.9");
  });

  it("falls back to package.json version when DIGICHAT_VERSION is unset or blank", async () => {
    const res = await GET();
    const body = await res.json();
    expect(body.version).toBe(packageVersion);
    expect(packageVersion).toMatch(/^\d+\.\d+\.\d+$/);
  });

  it("always reports license_status and never feeds it into ok", async () => {
    const { applyHeartbeatResult, resetLicenseStateForTests } = await import(
      "@/lib/license/state"
    );
    try {
      resetLicenseStateForTests();
      const unlicensed = await (await GET()).json();
      expect(unlicensed.license_status).toBe("unlicensed");
      expect(unlicensed.ok).toBe(true);

      // Revoked must not read as a downstream outage: ok stays true,
      // HTTP stays 200, license_status tells the truth.
      applyHeartbeatResult("denied", "heartbeat_deny_revoked");
      const revokedRes = await GET();
      const revoked = await revokedRes.json();
      expect(revoked.license_status).toBe("revoked");
      expect(revoked.license_detail).toBe("heartbeat_deny_revoked");
      expect(revoked.ok).toBe(true);
      expect(revokedRes.status).toBe(200);
    } finally {
      resetLicenseStateForTests();
    }
  });

  // "unreachable" is a bare catch, so before REF-3076 the cause was discarded
  // and the 503 was undiagnosable after the fact. These two cases pin the
  // distinction the run-watch ticket actually needed.
  it("logs which dependency and how it failed when the fetch throws", async () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    try {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockRejectedValue(new TypeError("fetch failed"))
      );
      const res = await GET();
      expect(res.status).toBe(503);

      const lines = spy.mock.calls.map((c) => String(c[0]));
      const digraphLines = lines.filter((l) => l.includes("[health] digraph"));
      expect(digraphLines.length).toBeGreaterThanOrEqual(1);
      // Names the dependency AND the host, so the failure is attributable.
      expect(digraphLines[0]).toContain("127.0.0.1:8000");
      // Distinguishes a connect/DNS failure from a timeout.
      expect(digraphLines[0]).toContain("TypeError");
      expect(digraphLines[0]).toContain("fetch failed");
    } finally {
      spy.mockRestore();
    }
  });

  it("reports an aborted ping as a timeout, distinct from a connect failure", async () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    try {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockRejectedValue(
          Object.assign(new Error("The operation was aborted."), {
            name: "AbortError",
          })
        )
      );
      await GET();

      const lines = spy.mock.calls.map((c) => String(c[0]));
      const digraphLines = lines.filter((l) => l.includes("[health] digraph"));
      expect(digraphLines.length).toBeGreaterThanOrEqual(1);
      expect(digraphLines[0]).toContain("aborted after 4000ms");
      // The timeout must NOT be reported as a connect error.
      expect(digraphLines[0]).not.toContain("fetch failed");
    } finally {
      spy.mockRestore();
    }
  });
});
