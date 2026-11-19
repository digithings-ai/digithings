/**
 * Foundry agent preflight (DigiChat 2.7.1 per-trial routing).
 *
 * A trial URL names its agent; an agent that does not exist on the project
 * must be refused before the chat stream opens, so the visitor gets a 404
 * instead of a 200 stream that fails a moment later. This test pins the
 * error shape the classifier maps — Azure core throws a RestError with
 * `statusCode` (some SDK wrappers only set `status`, and the protocol code
 * can be `AgentNotFound` / `agent_not_found`).
 */
import { describe, expect, it } from "vitest";
import { isFoundryAgentNotFound } from "./agent-lookup";

describe("isFoundryAgentNotFound", () => {
  it("maps Azure's not-found shapes", () => {
    expect(isFoundryAgentNotFound({ statusCode: 404 })).toBe(true);
    expect(isFoundryAgentNotFound({ status: 404 })).toBe(true);
    expect(isFoundryAgentNotFound({ code: "AgentNotFound", statusCode: 404 })).toBe(true);
    expect(isFoundryAgentNotFound({ code: "agent_not_found" })).toBe(true);
    expect(isFoundryAgentNotFound({ code: "AgentNotFound" })).toBe(true);
  });

  it("keeps every other upstream failure out of the trial-not-found path", () => {
    expect(isFoundryAgentNotFound({ statusCode: 401 })).toBe(false);
    expect(isFoundryAgentNotFound({ status: 500 })).toBe(false);
    expect(isFoundryAgentNotFound({ statusCode: 429 })).toBe(false);
    expect(isFoundryAgentNotFound(new Error("boom"))).toBe(false);
    expect(isFoundryAgentNotFound("404")).toBe(false);
    expect(isFoundryAgentNotFound(null)).toBe(false);
  });
});
