// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useThreadCompaction } from "./thread-compaction";

describe("local thread compaction", () => {
  afterEach(() => vi.useRealTimers());

  it("shows progress, then cuts the next request at the divider while preserving the transcript", () => {
    vi.useFakeTimers();
    const { result } = renderHook(() => useThreadCompaction(true));
    const prior = [{ id: "question", role: "user" }, { id: "reply", role: "assistant" }];
    act(() => result.current.compact(() => "reply"));
    expect(result.current.compactingAfter).toBe("reply");
    expect(result.current.requestMessages(prior)).toBe(prior);
    act(() => vi.runAllTimers());
    expect(result.current.compactingAfter).toBeUndefined();
    expect(result.current.dividers.has("reply")).toBe(true);
    const next = { id: "next", role: "user" };
    const transcript = [...prior, next];
    expect(result.current.requestMessages(transcript)).toEqual([next]);
    expect(transcript).toHaveLength(3);
    expect(result.current.requestMessages([{ id: "other", role: "user" }])).toEqual([
      { id: "other", role: "user" },
    ]);
  });

  it("preserves the previous context if the active turn changes before compaction finishes", () => {
    vi.useFakeTimers();
    const { result } = renderHook(() => useThreadCompaction(true));
    let anchor = "reply";
    act(() => result.current.compact(() => anchor));
    anchor = "different-reply";
    act(() => vi.runAllTimers());
    expect(result.current.dividers.size).toBe(0);
    expect(result.current.compactingAfter).toBeUndefined();
  });
});
