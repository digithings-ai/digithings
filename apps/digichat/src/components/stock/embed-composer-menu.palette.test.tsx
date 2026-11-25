// @vitest-environment happy-dom
"use client";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { EmbedComposerMenu } from "./embed-composer-menu";
import {
  DEFAULT_EMBED_CHAT_PREFS,
  EmbedChatPrefsProvider,
  type EmbedChatPrefsApi,
} from "@digithings-ai/ui/chat/stock";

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

describe("composer palette sync", () => {
  beforeEach(mountHost);
  afterEach(() => {
    document.body.replaceChildren();
  });

  it("lists agent MCP functions directly and keeps rows without descriptions plain", async () => {
    const api = prefs({
      toolControl: "agent",
      trialCommands: true,
      agentSurface: {
        tools: [{ kind: "azure_ai_search", label: "azure_ai_search" }],
        mcp: [{
          label: "datatap_mcp",
          description: "Search backup sources",
          tools: [],
          functions: [{ name: "Search.Content", description: "Find a matching item" }],
        }],
      },
    });
    const user = userEvent.setup();
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    const server = screen.getByRole("menuitem", { name: /datatap_mcp/ });
    expect(server.hasAttribute("aria-expanded")).toBe(false);
    const fnRow = screen.getByRole("menuitem", { name: /Search.Content/ });
    await user.hover(fnRow);
    expect(screen.getByText("Find a matching item")).toBeTruthy();
    const builtin = screen.getByRole("menuitem", { name: /azure_ai_search/ });
    expect(builtin.hasAttribute("aria-expanded")).toBe(false);
    expect(screen.getAllByRole("menuitem", { name: /azure_ai_search/ })).toHaveLength(1);
    expect(screen.queryAllByRole("menuitemcheckbox")).toHaveLength(0);
  });

  it("uses one accessible pane shell with a back control on trial submenus", async () => {
    const user = userEvent.setup();
    const api = prefs({ trialCommands: true, paletteFromDraft: true });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="language" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    expect(screen.getByRole("menu", { name: "/language" })).toBeTruthy();
    const nlRow = screen.getByRole("menuitemradio", { name: /\/nl/i });
    expect(nlRow.querySelector("span.flex-1")?.textContent).toBe("/nl");
    expect(nlRow.querySelector("[data-slot='palette-value']")?.textContent).toBe("Dutch · Nederlands");
    const enRow = screen.getByRole("menuitemradio", { name: /\/en/i });
    expect(enRow.querySelector("span.flex-1")?.textContent).toBe("/en");
    expect(enRow.querySelector("[data-slot='palette-value']")?.textContent).toBe("English");
    await user.click(screen.getByRole("menuitem", { name: "Back" }));
    expect(api.setComposerDraft).toHaveBeenCalledWith("/");
  });

  it("shows short /value labels without parent command across theme, view, and tools submenus (B3/B4)", () => {
    const themeApi = prefs({ themes: ["datatap-light", "datatap-dark"] });
    const { unmount: unmountTheme } = render(
      <EmbedChatPrefsProvider value={themeApi}>
        <EmbedComposerMenu kind="theme" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    const darkRow = screen.getByRole("menuitemradio", { name: /\/datatap-dark/i });
    expect(darkRow.querySelector("span.flex-1")?.textContent).toBe("/datatap-dark");
    expect(darkRow.querySelector("[data-slot='palette-value']")?.textContent).toBe("datatap · dark");
    unmountTheme();

    const viewApi = prefs({ trialCommands: true });
    const { unmount: unmountView } = render(
      <EmbedChatPrefsProvider value={viewApi}>
        <EmbedComposerMenu kind="view" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    const quietRow = screen.getByRole("menuitemradio", { name: /\/quiet/i });
    expect(quietRow.querySelector("span.flex-1")?.textContent).toBe("/quiet");
    expect(quietRow.querySelector("[data-slot='palette-value']")?.textContent).toBeTruthy();
    unmountView();

    const toolsApi = prefs({
      toolControl: "agent",
      trialCommands: true,
      agentSurface: {
        tools: [{ kind: "web_search_preview", label: "web_search_preview" }],
        mcp: [{ label: "datatap_mcp", tools: ["list_connections"] }],
      },
    });
    render(
      <EmbedChatPrefsProvider value={toolsApi}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    const wsRow = screen.getByRole("menuitem", { name: /\/web_search_preview/ });
    expect(wsRow.querySelector("span.flex-1")?.textContent).toBe("/web_search_preview");
  });

  it("opens the /scrollbar submenu and selects auto without closing the menu", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const api = prefs({ trialCommands: true, paletteFromDraft: false });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="settings" onClose={onClose} />
      </EmbedChatPrefsProvider>,
    );
    await user.click(screen.getByRole("menuitem", { name: /\/scrollbar/i }));
    expect(api.setScrollbars).not.toHaveBeenCalled();
    expect(screen.getByRole("menu", { name: "/scrollbar" })).toBeTruthy();
    await user.click(screen.getByRole("menuitemradio", { name: /\/auto/i }));
    expect(api.setScrollbars).toHaveBeenCalledWith("auto");
    expect(onClose).not.toHaveBeenCalled();
  });

  it("lists only the deployment themes when an allowlist is configured", () => {
    const api = prefs({ themes: ["datatap-light", "datatap-dark"] });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="theme" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    const rows = screen.getAllByRole("menuitemradio");
    expect(rows).toHaveLength(2);
    expect(screen.getByRole("menuitemradio", { name: /datatap-light/i })).toBeTruthy();
    expect(screen.getByRole("menuitemradio", { name: /datatap-dark/i })).toBeTruthy();
  });

  it("filters /theme datatap to both modes without preselecting one, and keeps unique ids exact", () => {
    const show = (paletteQuery: string) => {
      const api = prefs({ themes: ["datatap-light", "datatap-dark"], paletteQuery: "" });
      const tree = (
        <EmbedChatPrefsProvider value={api}>
          <EmbedComposerMenu kind="theme" onClose={vi.fn()} />
        </EmbedChatPrefsProvider>
      );
      const view = render(tree);
      api.paletteQuery = paletteQuery;
      view.rerender(
        <EmbedChatPrefsProvider value={{ ...api }}>
          <EmbedComposerMenu kind="theme" onClose={vi.fn()} />
        </EmbedChatPrefsProvider>,
      );
      const rows = screen.getAllByRole("menuitemradio");
      const cursor = rows.filter((row) => row.getAttribute("data-cursor") === "true");
      view.unmount();
      return { count: rows.length, cursor: cursor.map((row) => row.textContent ?? "") };
    };
    // A shared palette alias filters; both modes stay, the first is only the default cursor.
    expect(show("datatap").count).toBe(2);
    // A unique id keeps the full list and highlights exactly its own row.
    const exact = show("datatap-dark");
    expect(exact.count).toBe(2);
    expect(exact.cursor).toHaveLength(1);
    expect(exact.cursor[0]).toMatch(/datatap-dark/);
    const light = show("datatap-light");
    expect(light.cursor[0]).toMatch(/datatap-light/);
  });

  it("flips scroll follow/free from the main palette, naming the state it switches to", async () => {
    const user = userEvent.setup();
    const api = prefs();
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="settings" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    const toFree = await screen.findByRole("menuitemcheckbox", { name: /scroll free/i });
    await user.click(toFree);
    expect(api.setScroll).toHaveBeenCalledWith("free");

    document.body.replaceChildren();
    mountHost();
    const free = prefs({ prefs: { ...DEFAULT_EMBED_CHAT_PREFS, scroll: "free" } });
    render(
      <EmbedChatPrefsProvider value={free}>
        <EmbedComposerMenu kind="settings" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    const toFollow = await screen.findByRole("menuitemcheckbox", { name: /scroll follow/i });
    await user.click(toFollow);
    expect(free.setScroll).toHaveBeenCalledWith("follow");
  });

  it("writes /language English when that row is chosen and filters as the user types", async () => {
    const user = userEvent.setup();
    const api = prefs({ paletteQuery: "eng" });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="language" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    expect(screen.getByRole("menuitemradio", { name: /\/en English/i })).toBeTruthy();
    expect(screen.queryByRole("menuitemradio", { name: /\/nl/i })).toBeNull();

    api.paletteQuery = "";
    document.body.replaceChildren();
    mountHost();
    const open = prefs();
    render(
      <EmbedChatPrefsProvider value={open}>
        <EmbedComposerMenu kind="language" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    await user.click(screen.getByRole("menuitemradio", { name: /\/en English/i }));
    expect(open.setLanguage).toHaveBeenCalledWith("en");
    expect(open.setComposerDraft).toHaveBeenCalledWith("/language English");
  });

  it("writes the theme row the arrow lands on", async () => {
    const user = userEvent.setup();
    const api = prefs();
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="theme" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    await user.keyboard("{ArrowDown}");
    expect(api.setComposerDraft).toHaveBeenCalledWith(expect.stringMatching(/^\/theme /));
  });

  it("toggles a tool from /tools on an unlocked host", async () => {
    const user = userEvent.setup();
    const api = prefs({ toolControl: "toggle", hasDigisearch: true });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    await user.click(screen.getByRole("menuitemcheckbox", { name: /^\/digisearch/ }));
    expect(api.setDigisearch).toHaveBeenCalledWith(!api.prefs.digisearch);
  });

  it("lists foundry tools read-only", async () => {
    // An agent surface renders the backend's own rows (5e6cd7dff16): the
    // Foundry tool type is the label, with no `/` prefix, and nothing here is a
    // control — there is no checkbox to toggle.
    const user = userEvent.setup();
    const api = prefs({
      toolControl: "agent",
      agentSurface: {
        agent: "trial-agent",
        tools: [
          { kind: "file_search", label: "file_search" },
          { kind: "code_interpreter", label: "code_interpreter" },
        ],
        mcp: [
          { label: "records", host: "records.example.invalid", tools: ["records_list", "records_open"] },
        ],
      },
    });
    const { unmount } = render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    expect(screen.queryAllByRole("menuitemcheckbox")).toHaveLength(0);
    const fileSearch = screen.getByRole("menuitem", { name: /^\/file_search/ });
    expect(fileSearch.hasAttribute("aria-checked")).toBe(false);
    expect(screen.getByRole("menuitem", { name: /^\/records(?: |$)/ })).toBeTruthy();
    expect(screen.queryByText(/managed by the agent/i)).toBeNull();
    await user.click(fileSearch);
    expect(api.setExtraTool).not.toHaveBeenCalled();
    expect(api.setDigisearch).not.toHaveBeenCalled();
    unmount();

    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="mcp" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    expect(screen.getByRole("menuitem", { name: /^\/records(?: |$)/ })).toBeTruthy();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByText(/managed by the agent/i)).toBeNull();
  });

  it("lists tenantb tools and MCP servers without toggling them", async () => {
    const user = userEvent.setup();
    const api = prefs({
      toolControl: "locked",
      mcpServers: [
        { id: "desk", label: "Support tickets" },
        { id: "digisearch", label: "Help search" },
        { id: "digivault", label: "Knowledge vault" },
      ],
      allowAddMcp: true,
    });
    const { unmount } = render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    expect(screen.getByRole("menuitemcheckbox", { name: /^\/desk/ })).toBeTruthy();
    expect(screen.getByRole("menuitemcheckbox", { name: /^\/digisearch/ })).toBeTruthy();
    expect(screen.getByRole("menuitemcheckbox", { name: /^\/digivault/ })).toBeTruthy();
    await user.click(screen.getByRole("menuitemcheckbox", { name: /^\/desk/ }));
    expect(api.setExtraTool).not.toHaveBeenCalled();
    unmount();

    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="mcp" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    await user.click(screen.getByRole("menuitem", { name: /^desk/ }));
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByRole("menuitem", { name: /mcp new/i })).toBeNull();
  });
});

/** The /tools page as text: one line per row, the branch glyph, label and value. */
function toolsTree(): string {
  return Array.from(document.querySelectorAll<HTMLElement>("button[id^='dc-menu-']"))
    .map((row) => {
      const glyph = row.querySelector("[data-slot='tools-tree-branch']")?.textContent ?? "";
      const label = row.querySelector("span.flex-1")?.textContent ?? "";
      const value = row.querySelector("span.ml-auto")?.textContent ?? "";
      const left = glyph ? `  ${glyph} ${label}` : label;
      return `${left.padEnd(28)} ${value}`.trimEnd();
    })
    .join("\n");
}

describe("/tools tree", () => {
  beforeEach(mountHost);
  afterEach(() => {
    document.body.replaceChildren();
  });

  const servers = [
    {
      id: "desk",
      label: "Support tickets",
      tools: [
        { id: "desk_search_tickets", label: "search_tickets" },
        { id: "desk_get_ticket", label: "get_ticket" },
        { id: "desk_ticket_report", label: "ticket_report" },
      ],
    },
  ];

  it("lists each service as /slash with its tools under it", () => {
    const api = prefs({
      toolControl: "toggle",
      hasDigisearch: true,
      hasVault: true,
      mcpServers: servers,
      extraToolOn: (id: string) => id !== "desk_get_ticket",
    });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    expect(toolsTree()).toMatchInlineSnapshot(`
      "/digisearch                  On
        ├─ digisearch              On
        └─ digisearch_fetch_all    On
      /digivault                   On
        ├─ digivault_search_notes  On
        └─ digivault_get_note      On
      /desk                        On
        ├─ desk_search_tickets     On
        ├─ desk_get_ticket         Off
        └─ desk_ticket_report      On"
    `);
  });

  it("keeps one row per id when the capability and an MCP server share it", () => {
    // The duplicate digisearch/digivault row: the capability pushes a service
    // row and the same id also arrives from mcpServers. One backend id, one row.
    const api = prefs({
      toolControl: "toggle",
      hasDigisearch: true,
      hasVault: true,
      mcpServers: [
        { id: "digisearch", label: "Help search" },
        { id: "digivault", label: "Knowledge vault" },
      ],
    });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    expect(screen.getAllByRole("menuitemcheckbox", { name: /^\/digisearch/ })).toHaveLength(1);
    expect(screen.getAllByRole("menuitemcheckbox", { name: /^\/digivault/ })).toHaveLength(1);
    // The surviving row still carries the service's tools.
    expect(screen.getByRole("menuitem", { name: /^digisearch_fetch_all/ })).toBeTruthy();
  });

  it("keeps the tree when the agent owns the tools", () => {
    // The install config is a second name source and is not used on an agent
    // surface: the tree comes from the backend rows, display only, so the
    // service rows carry a tool count and the tools carry no state
    // (5e6cd7dff16). Same shape as the install list, one source.
    const api = prefs({
      toolControl: "agent",
      hasDigisearch: true,
      hasVault: true,
      mcpServers: servers,
      agentSurface: {
        agent: "digichat-dev",
        tools: [],
        mcp: [
          { label: "digisearch", tools: ["digisearch", "digisearch_fetch_all"] },
          { label: "digivault", tools: ["digivault_search_notes", "digivault_get_note"] },
          {
            label: "desk",
            tools: ["desk_search_tickets", "desk_get_ticket", "desk_ticket_report"],
          },
        ],
      },
    });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    expect(toolsTree()).toMatchInlineSnapshot(`
      "digisearch                   2 tools
        ├─ digisearch
        └─ digisearch_fetch_all
      digivault                    2 tools
        ├─ digivault_search_notes
        └─ digivault_get_note
      desk                         3 tools
        ├─ desk_search_tickets
        ├─ desk_get_ticket
        └─ desk_ticket_report"
    `);
    // Nothing on this page is a control the user can switch.
    expect(screen.queryAllByRole("menuitemcheckbox")).toHaveLength(0);
  });

  it("shows tool names only, without a note in parentheses", () => {
    const api = prefs({
      toolControl: "locked",
      mcpServers: [
        {
          id: "search",
          label: "Help search (help docs)",
          tools: [
            { id: "search_help", label: "search_help (help docs)" },
            { id: "search_older", label: "search_older (past tickets)" },
          ],
        },
      ],
    });
    const { unmount } = render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    expect(toolsTree()).toMatchInlineSnapshot(`
      "/search                      On
        ├─ search_help             On
        └─ search_older            On"
    `);
    unmount();
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="mcp" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    expect(screen.getByRole("menuitem", { name: /^search/ })).toBeTruthy();
    expect(document.body.textContent ?? "").not.toMatch(/\(help docs\)|\(past tickets\)/);
  });

  it("toggles a configured tool, and a built-in tool follows its service", async () => {
    const user = userEvent.setup();
    const api = prefs({ toolControl: "toggle", hasDigisearch: true, mcpServers: servers });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    await user.click(screen.getByRole("menuitemcheckbox", { name: /^desk_get_ticket/ }));
    expect(api.setExtraTool).toHaveBeenCalledWith("desk_get_ticket", false);
    await user.click(screen.getByRole("menuitem", { name: /^digisearch_fetch_all/ }));
    expect(api.setDigisearch).not.toHaveBeenCalled();
    expect(api.setExtraTool).toHaveBeenCalledTimes(1);
  });

  it("lists configured tools instead of the built-ins when the deployment names them", () => {
    const api = prefs({
      toolControl: "toggle",
      hasDigisearch: true,
      catalogTools: [
        {
          id: "digisearch",
          label: "Search",
          // The tool row shows the backend id, so the fixture carries a real
          // one rather than reusing the server id.
          tools: [{ id: "digisearch_search_docs", label: "search_docs" }],
        },
      ],
    });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
      </EmbedChatPrefsProvider>,
    );
    expect(toolsTree()).toMatchInlineSnapshot(`
      "/digisearch                  On
        └─ digisearch_search_docs  On"
    `);
  });
});
