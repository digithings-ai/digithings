// @vitest-environment happy-dom
"use client";

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { load as loadYaml } from "js-yaml";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { EmbedComposerMenu } from "./embed-composer-menu";
import {
  DEFAULT_EMBED_CHAT_PREFS,
  EmbedChatPrefsProvider,
  type EmbedChatPrefsApi,
} from "@digithings-ai/ui/chat/stock";
import { toDigichatClientConfig } from "@/lib/deploy-config/client-projection";
import { expandDigichatDocument } from "@/lib/deploy-config/loader";
import { parseDigichatConfig } from "@/lib/deploy-config/schema";
import { toolControlFor } from "@/lib/tool-control";

// The trial's /tools page, rendered from the fixture that carries the trial's
// bound tool catalog — the per-trial overlay itself is a private client
// deployment asset. Nothing here calls a model or the network.

/** Every tool the trial's Foundry agent is bound to, in its group order. */
const AGENT_TOOLS: ReadonlyArray<readonly string[]> = [
  [
    "list_connections",
    "connect_source",
    "connect_destination",
    "disconnect_connection",
    "discover_users",
    "discover_groups",
    "browse_source_items",
    "preview_item",
  ],
  [
    "list_collectors",
    "get_collector",
    "create_email_collector",
    "create_sharepoint_site_collector",
    "create_files_collector",
    "create_teams_collector",
    "run_collector",
    "stop_collector",
    "get_collector_status",
    "update_collector",
    "delete_collector",
  ],
  ["collect_email", "collect_sharepoint_site", "collect_files"],
  ["create_restore_job"],
  [
    "list_running_collectors",
    "get_running_collector_accounts",
    "list_collector_reports",
    "get_collector_report_accounts",
    "list_datamanagement_reports",
    "get_datamanagement_report_accounts",
    "get_collection_stats",
    "get_collection_summary",
  ],
  [
    "search_content",
    "count_content",
    "get_item",
    "search_content_advanced",
    "list_searchable_fields",
    "get_conversation_thread",
    "get_channel_thread",
    "find_related_items",
    "search_attachments",
    "summarize_content",
  ],
  ["azure_ai_search"],
];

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

/** The server id the foundry deployment names, read from its own document. */
let foundryServerId = "";

function trialClient() {
  const name = "fixtures/foundry-trial.yaml";
  const cfg = parseDigichatConfig(
    expandDigichatDocument(loadYaml(readFileSync(resolve(__dirname, "../../../config", name), "utf8"))),
    name,
  );
  const client = toDigichatClientConfig(cfg.deployment!);
  foundryServerId = client.tools.catalog[0]?.id ?? "";
  return client;
}

/**
 * The backend prefixes each MCP tool id with its server id; the row must show
 * that id, never the deployment's short tool label.
 */
const toolIdPrefix = (): string => {
  trialClient();
  if (!foundryServerId) throw new Error("the foundry deployment names no MCP server");
  return `${foundryServerId}__`;
};
const rawToolId = (name: string) => `${toolIdPrefix()}${name}`;

/**
 * The expected page on an agent surface: the service row with its tool count,
 * then every backend tool id. There are no group headings and no state, and the
 * ids are the ones the backend calls — never the deployment's short labels.
 */
function expectedPage(service: string, ids: readonly string[]): string {
  const lines = [`${service.padEnd(40)} ${ids.length} tools`];
  ids.forEach((id, i) => {
    const glyph = i === ids.length - 1 ? "└─" : "├─";
    // No value on a tool row, so the page leaves no padding behind it.
    lines.push(`  ${glyph} ${id}`);
  });
  return lines.join("\n");
}

/** The /tools page as text: headings, tree rows and each row's value.
 *  Each command row is wrapped so its one-line description can sit under it,
 *  so the list is the wrapper's parent, not the button's.
 */
function toolsPage(): string {
  const menu = document.querySelector("button[id^='dc-menu-']")?.parentElement?.parentElement;
  if (!menu) return "";
  return Array.from(menu.querySelectorAll<HTMLElement>("[role='presentation'], button[id^='dc-menu-']"))
    .map((el) => {
      if (el.getAttribute("role") === "presentation") return `  # ${el.textContent ?? ""}`;
      if (!el.id.startsWith("dc-menu-")) return null;
      const glyph = el.querySelector("[data-slot='tools-tree-branch']")?.textContent ?? "";
      const label = el.querySelector("span.flex-1")?.textContent ?? "";
      const value = el.querySelector("span.ml-auto")?.textContent ?? "";
      const left = glyph ? `  ${glyph} ${label}` : label;
      return `${left.padEnd(40)} ${value}`.trimEnd();
    })
    .filter((line): line is string => line !== null)
    .join("\n");
}

describe("Foundry trial /tools", () => {
  beforeEach(mountHost);
  afterEach(() => {
    document.body.replaceChildren();
  });

  it("lists every agent tool under its service, read-only", async () => {
    const client = trialClient();
    const toolControl = toolControlFor({
      backendType: client.backendType,
      allowUserToggle: client.tools.allowUserToggle,
      lockSessionControls: client.gate.lockSessionControls,
    });
    expect(toolControl).toBe("agent");

    const service = client.tools.catalog[0]!;
    const tools = service.tools ?? [];
    // The catalog keeps the deployment's grouping and short labels, and the
    // projection prefixes each id with the server id the backend calls.
    const groups = [...new Set(tools.map((tool) => tool.group ?? ""))];
    expect(groups).toHaveLength(AGENT_TOOLS.length);
    expect(tools.map((tool) => tool.label)).toEqual(AGENT_TOOLS.flat());
    expect(tools.map((tool) => tool.id)).toEqual(AGENT_TOOLS.flat().map(rawToolId));

    // The page draws the backend's own surface (5e6cd7dff16), so the backend
    // reports these ids as one server's tool list.
    const api = prefs({
      toolControl,
      // A stored "off" must not show: the agent's tools are always on.
      extraToolOn: () => false,
      catalogTools: client.tools.catalog,
      agentSurface: {
        agent: service.id,
        tools: [],
        mcp: [{ label: service.id, host: "example.invalid", tools: tools.map((tool) => tool.id) }],
      },
    });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );

    expect(toolsPage()).toBe(expectedPage(service.id, tools.map((tool) => tool.id)));
    // The service row plus its 42 tools, none of them a control.
    expect(document.querySelectorAll("button[id^='dc-menu-']")).toHaveLength(43);
    expect(screen.queryAllByRole("menuitemcheckbox")).toHaveLength(0);
    expect(document.body.textContent ?? "").not.toMatch(/managed by/i);

    const user = userEvent.setup();
    await user.click(
      screen.getByRole("menuitem", { name: `${service.id} ${tools.length} tools` }),
    );
    await user.click(screen.getByRole("menuitem", { name: rawToolId("delete_collector") }));
    expect(api.setExtraTool).not.toHaveBeenCalled();
    expect(api.setDigisearch).not.toHaveBeenCalled();
  });
});
