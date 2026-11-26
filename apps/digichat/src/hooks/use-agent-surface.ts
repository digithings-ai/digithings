"use client";

import { useEffect, useState } from "react";
import type { AgentSurface } from "@digithings-ai/ui/chat/stock";
import { p } from "@/lib/base-path";
import { resolveEmbedHost } from "@/lib/embed-gate";
import { TRIAL_TOKEN_HEADER } from "@/lib/trial-token-header";

const TRIAL_AGENT_REFRESH = "digichat:trial-agent-surface-refresh";

export function refreshTrialAgentSurface(trialId: string): void {
  window.dispatchEvent(new CustomEvent(TRIAL_AGENT_REFRESH, { detail: trialId }));
}

/** Which chat's agent to read: the embed tenant, or the `/t/{id}` trial. */
export type AgentSurfaceSource =
  | { kind: "embed"; token?: string | null; host?: string | null }
  | { kind: "trial"; trialId: string; token?: string };

/** The fields of a route body the toolbar may render, and nothing else. */
export function parseAgentSurface(json: unknown): AgentSurface | null {
  const body = json as Partial<AgentSurface> | null;
  if (!body || !Array.isArray(body.tools) || !Array.isArray(body.mcp)) return null;
  const text = (value: unknown): value is string => typeof value === "string" && value.length > 0;
  return {
    ...(text(body.agent) ? { agent: body.agent } : {}),
    ...(text(body.model) ? { model: body.model } : {}),
    tools: body.tools
      .filter((tool) => text(tool?.kind) && text(tool?.label))
      .map((tool) => ({
        kind: tool.kind,
        label: tool.label,
        ...(text(tool.detail) ? { detail: tool.detail } : {}),
        ...(text(tool.description) ? { description: tool.description } : {}),
        ...(text(tool.functionName) ? { functionName: tool.functionName } : {}),
      })),
    mcp: body.mcp
      .filter((server) => text(server?.label))
      .map((server) => ({
        label: server.label,
        ...(text(server.host) ? { host: server.host } : {}),
        tools: Array.isArray(server.tools) ? server.tools.filter(text) : [],
        ...(text(server.description) ? { description: server.description } : {}),
        ...(Array.isArray(server.functions) ? {
          functions: server.functions.flatMap((fn: { name?: unknown; description?: unknown } | null) => text(fn?.name) ? [{
            name: fn.name,
            ...(text(fn.description) ? { description: fn.description } : {}),
          }] : []),
        } : {}),
      })),
  };
}

/**
 * The Foundry agent's tools and MCP servers, fetched once per mount from
 * `GET /api/agent-surface`. Null until it lands and on any failure: the
 * toolbar then shows the agent, provider and language only. `null` source
 * (not a Foundry chat) never fetches.
 */
export function useAgentSurface(source: AgentSurfaceSource | null): AgentSurface | null {
  const [surface, setSurface] = useState<AgentSurface | null>(null);
  const [revision, setRevision] = useState(0);
  const kind = source?.kind ?? null;
  const token = source?.kind === "embed" ? (source.token ?? "") : "";
  const host = source?.kind === "embed" ? (source.host ?? "") : "";
  const trialId = source?.kind === "trial" ? source.trialId : "";
  const trialToken = source?.kind === "trial" ? (source.token ?? "") : "";

  useEffect(() => {
    if (!trialId) return;
    const refresh = (event: Event) => {
      if (event instanceof CustomEvent && event.detail === trialId) setRevision((value) => value + 1);
    };
    window.addEventListener(TRIAL_AGENT_REFRESH, refresh);
    return () => window.removeEventListener(TRIAL_AGENT_REFRESH, refresh);
  }, [trialId]);

  useEffect(() => {
    if (!kind) return;
    let cancelled = false;
    const headers: Record<string, string> = {};
    let url = p("/api/agent-surface");
    if (kind === "trial") {
      url += `?trialId=${encodeURIComponent(trialId)}`;
      if (trialToken) headers[TRIAL_TOKEN_HEADER] = trialToken;
    } else {
      headers["X-Embed-Host"] = resolveEmbedHost(host || undefined);
      if (token) headers["X-Embed-Token"] = token;
    }
    fetch(url, { headers, cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((json: unknown) => {
        if (!cancelled) setSurface(parseAgentSurface(json));
      })
      .catch(() => {
        if (!cancelled) setSurface(null);
      });
    return () => {
      cancelled = true;
    };
  }, [kind, token, host, trialId, trialToken, revision]);

  return surface;
}
