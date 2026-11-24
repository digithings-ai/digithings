// @vitest-environment happy-dom
"use client";

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { EmbedComposerMenu } from "./embed-composer-menu";
import {
  DEFAULT_EMBED_CHAT_PREFS,
  EmbedChatPrefsProvider,
  type AgentSurface,
  type EmbedChatPrefsApi,
} from "@digithings-ai/ui/chat/stock";

const here = dirname(fileURLToPath(import.meta.url));
const menuSource = readFileSync(join(here, "embed-composer-menu.tsx"), "utf8");

function prefs(over: Partial<EmbedChatPrefsApi> = {}): EmbedChatPrefsApi {
  return {
    prefs: { ...DEFAULT_EMBED_CHAT_PREFS },
    setWebSearch: vi.fn(),
    setDigisearch: vi.fn(),
    setVault: vi.fn(),
    setExtraTool: vi.fn(),
    extraToolOn: () => true,
    setMcpConfig: vi.fn(),
    removeMcpConfig: vi.fn(),
    setLanguage: vi.fn(),
    setView: vi.fn(),
    setThinking: vi.fn(),
    setModel: vi.fn(),
    setEffort: vi.fn(),
    setSearchEngine: vi.fn(),
    setToolbar: vi.fn(),
    setScrollbars: vi.fn(),
    setDensity: vi.fn(),
    setScroll: vi.fn(),
    reset: vi.fn(),
    tenantAllowsWeb: false,
    showByok: false,
    showModels: true,
    hasDigisearch: false,
    hasVault: false,
    hasSessions: false,
    hasArtifacts: false,
    allowUserMcp: false,
    allowAddMcp: false,
    catalogTools: [],
    mcpServers: [],
    sessionKey: "t",
    openSettings: vi.fn(),
    openHelp: vi.fn(),
    openTools: vi.fn(),
    openMcp: vi.fn(),
    openByok: vi.fn(),
    openModels: vi.fn(),
    openEffort: vi.fn(),
    openSearchEngine: vi.fn(),
    openView: vi.fn(),
    openDensity: vi.fn(),
    openThinking: vi.fn(),
    openLanguage: vi.fn(),
    openSessions: vi.fn(),
    openArtifacts: vi.fn(),
    newThread: vi.fn(),
    compactThread: vi.fn(),
    undo: vi.fn(),
    redo: vi.fn(),
    setComposerDraft: vi.fn(),
    composerDraftBound: true,
    ...over,
  };
}

function mountHost() {
  const wrap = document.createElement("div");
  wrap.setAttribute("data-thread-skin", "digichat");
  wrap.innerHTML = `<div class="aui-composer-root"></div>`;
  document.body.appendChild(wrap);
}

const MIXED_SURFACE: AgentSurface = {
  tools: [
    { kind: "azure_ai_search", label: "azure_ai_search" },
    {
      kind: "web_search_preview",
      label: "web_search_preview",
      description: "Search public web pages for current facts.",
    },
  ],
  mcp: [
    {
      label: "datatap_mcp",
      host: "datatap-dev-mcp.azurewebsites.net",
      description: "Query backup catalogs and search indexed content.",
      tools: [],
      functions: [
        { name: "list_connections", description: "List configured backup connections." },
        { name: "search_content", description: "Search indexed files across connectors." },
        { name: "ping_health" },
      ],
    },
    {
      label: "empty_mcp",
      host: "empty.example.net",
      tools: [],
      functions: [],
    },
  ],
};

describe("read-only tools / MCP rows — Req 1 (no empty dropdown) & Req 3 (full scrollable list)", () => {
  beforeEach(mountHost);
  afterEach(() => {
    document.body.replaceChildren();
  });

  it("removes 'No description reported' and 'No functions reported' from source and rendered output", () => {
    expect(menuSource).not.toMatch(/No description reported/i);
    expect(menuSource).not.toMatch(/No functions reported/i);

    const api = prefs({
      toolControl: "agent",
      trialCommands: true,
      agentSurface: MIXED_SURFACE,
    });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/No description reported/i);
    expect(text).not.toMatch(/No functions reported/i);
  });

  it("renders rows without description as plain rows: no chevron, no aria-expanded, not toggle-able", async () => {
    const user = userEvent.setup();
    const api = prefs({
      toolControl: "agent",
      trialCommands: true,
      agentSurface: MIXED_SURFACE,
    });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );

    const plainBuiltin = screen.getByRole("menuitem", { name: /azure_ai_search/ });
    expect(plainBuiltin.tagName).not.toBe("BUTTON");
    expect(plainBuiltin.hasAttribute("aria-expanded")).toBe(false);
    expect(plainBuiltin.textContent).not.toMatch(/[▸▾]/);

    const plainFn = screen.getByRole("menuitem", { name: /ping_health/ });
    expect(plainFn.tagName).not.toBe("BUTTON");
    expect(plainFn.hasAttribute("aria-expanded")).toBe(false);
    expect(plainFn.textContent).not.toMatch(/[▸▾]/);

    const emptyServer = screen.getByRole("menuitem", { name: /empty_mcp/ });
    expect(emptyServer.hasAttribute("aria-expanded")).toBe(false);
    expect(emptyServer.textContent).not.toMatch(/[▸▾]/);

    // Clicking a plain row does not expand or add rows
    const rowCountBefore = screen.getAllByRole("menuitem").length;
    await user.click(plainBuiltin);
    await user.click(plainFn);
    await user.click(emptyServer);
    expect(screen.getAllByRole("menuitem")).toHaveLength(rowCountBefore);
  });

  it("shows the full tool list directly on open without an extra dropdown click", () => {
    const api = prefs({
      toolControl: "agent",
      trialCommands: true,
      agentSurface: MIXED_SURFACE,
    });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );

    // All MCP functions are visible immediately, with no chevron on the server row
    const server = screen.getByRole("menuitem", { name: /datatap_mcp/ });
    expect(server.hasAttribute("aria-expanded")).toBe(false);
    expect(server.textContent).not.toMatch(/[▸▾]/);
    expect(screen.getByRole("menuitem", { name: /list_connections/ })).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: /search_content/ })).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: /ping_health/ })).toBeTruthy();
  });

  it("renders all 40 tools in a height-capped, scrollable container without collapsing", () => {
    const fortyFunctions = Array.from({ length: 40 }, (_, i) => ({
      name: `tool_${String(i + 1).padStart(2, "0")}`,
      description: `Description for tool ${i + 1}`,
    }));
    const api = prefs({
      toolControl: "agent",
      trialCommands: true,
      agentSurface: {
        tools: [],
        mcp: [{ label: "big_mcp", host: "big.example.net", tools: [], functions: fortyFunctions }],
      },
    });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="mcp" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );

    expect(screen.getByRole("menuitem", { name: /tool_01/ })).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: /tool_40/ })).toBeTruthy();

    const body = document.querySelector<HTMLElement>(".dc-composer-menu-body");
    expect(body).not.toBeNull();
    expect(body?.className).toMatch(/overflow-y-auto/);
    expect(body?.className).toMatch(/max-h-/);
  });
});
