// @vitest-environment happy-dom
import { renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useAgentSurface } from "./use-agent-surface";

const ID = "b8a589749b7d462fac20d17242be2db7";
const SURFACE = { agent: "a", tools: [], mcp: [] };

afterEach(() => vi.unstubAllGlobals());

function stubFetch() {
  const fetchMock = vi.fn(async () => new Response(JSON.stringify(SURFACE)));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("useAgentSurface trial source", () => {
  it("sends the trial token in the trial header, never in the URL", async () => {
    const fetchMock = stubFetch();
    const { result } = renderHook(() =>
      useAgentSurface({ kind: "trial", trialId: ID, token: "tok-123" }),
    );
    await waitFor(() => expect(result.current).not.toBeNull());
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain(`trialId=${ID}`);
    expect(url).not.toContain("tok-123");
    expect((init.headers as Record<string, string>)["x-trial-access-token"]).toBe("tok-123");
  });

  it("omits the header when there is no token", async () => {
    const fetchMock = stubFetch();
    renderHook(() => useAgentSurface({ kind: "trial", trialId: ID }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(init.headers as Record<string, string>).not.toHaveProperty("x-trial-access-token");
  });
});
