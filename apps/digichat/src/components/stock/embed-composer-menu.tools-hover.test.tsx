// @vitest-environment happy-dom
"use client";

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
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
      label: "synthetic-oem_mcp",
      host: "synthetic-oem-dev-mcp.azurewebsites.net",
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
    const server = screen.getByRole("menuitem", { name: /synthetic-oem_mcp/ });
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

describe("read-only tools / MCP rows — Req 2 (hover & focus descriptions, touch tap, keyboard nav)", () => {
  beforeEach(mountHost);
  afterEach(() => {
    document.body.replaceChildren();
    vi.restoreAllMocks();
  });

  it("hides descriptions initially, reveals on hover, wires aria-describedby, and hides on mouse leave", async () => {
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

    const fnRow = screen.getByRole("menuitem", { name: /list_connections/ });
    expect(screen.queryByText("List configured backup connections.")).toBeNull();
    expect(fnRow.getAttribute("aria-describedby")).toBeNull();

    await user.hover(fnRow);
    const desc = screen.getByText("List configured backup connections.");
    expect(desc).toBeTruthy();
    expect(fnRow.getAttribute("aria-describedby")).toBe(desc.id);

    await user.unhover(fnRow);
    expect(screen.queryByText("List configured backup connections.")).toBeNull();
    expect(fnRow.getAttribute("aria-describedby")).toBeNull();
  });

  it("reveals description on keyboard focus (tabIndex=0) with aria-describedby and hides on blur", () => {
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

    const builtin = screen.getByRole("menuitem", { name: /web_search_preview/ });
    expect(builtin.getAttribute("tabindex")).toBe("0");
    expect(screen.queryByText("Search public web pages for current facts.")).toBeNull();

    fireEvent.focus(builtin);
    const desc = screen.getByText("Search public web pages for current facts.");
    expect(desc).toBeTruthy();
    expect(builtin.getAttribute("aria-describedby")).toBe(desc.id);

    fireEvent.blur(builtin);
    expect(screen.queryByText("Search public web pages for current facts.")).toBeNull();
    expect(builtin.getAttribute("aria-describedby")).toBeNull();
  });

  it("does not stick open on desktop click + mouse leave, and toggles on/off on touch tap even while focused", async () => {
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

    const fnRow = screen.getByRole("menuitem", { name: /search_content/ });

    // Realistic desktop hover -> pointerDown -> focus -> click -> mouseLeave sequence:
    // the button retains DOM focus after click, yet leaving must close the description.
    fireEvent.mouseEnter(fnRow);
    expect(screen.getByText("Search indexed files across connectors.")).toBeTruthy();
    fireEvent.pointerDown(fnRow, { pointerType: "mouse" });
    fnRow.focus();
    fireEvent.click(fnRow);
    expect(document.activeElement).toBe(fnRow);
    fireEvent.mouseLeave(fnRow);
    expect(document.activeElement).toBe(fnRow);
    expect(screen.queryByText("Search indexed files across connectors.")).toBeNull();

    // Realistic touch tap sequence (pointerDown touch + compatibility mouseEnter + focus + click):
    // first tap opens; second tap closes even while the button stays focused.
    fireEvent.pointerDown(fnRow, { pointerType: "touch" });
    fireEvent.mouseEnter(fnRow);
    fnRow.focus();
    fireEvent.click(fnRow);
    expect(document.activeElement).toBe(fnRow);
    expect(screen.getByText("Search indexed files across connectors.")).toBeTruthy();

    fireEvent.pointerDown(fnRow, { pointerType: "touch" });
    fireEvent.mouseEnter(fnRow);
    fnRow.focus();
    fireEvent.click(fnRow);
    expect(document.activeElement).toBe(fnRow);
    expect(screen.queryByText("Search indexed files across connectors.")).toBeNull();

    // Media-query (hover: none) branch: opens on first tap and closes on second tap while focused.
    vi.spyOn(window, "matchMedia").mockImplementation((query: string) => ({
      matches: query === "(hover: none)",
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));
    await user.click(fnRow);
    expect(document.activeElement).toBe(fnRow);
    expect(screen.getByText("Search indexed files across connectors.")).toBeTruthy();

    await user.click(fnRow);
    expect(document.activeElement).toBe(fnRow);
    expect(screen.queryByText("Search indexed files across connectors.")).toBeNull();
  });

  describe("hybrid devices: touch is scoped to the tap, a real mouse still hovers", () => {
    const DESC_A = "Search indexed files across connectors.";
    const DESC_B = "List configured backup connections.";

    function mockHybrid() {
      // Primary input is touch (hover: none, pointer: coarse) but a mouse is attached.
      vi.spyOn(window, "matchMedia").mockImplementation((query: string) => ({
        matches: query === "(hover: none)" || query === "(pointer: coarse)" || query === "(any-hover: hover)",
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      }));
    }

    function renderTools() {
      render(
        <EmbedChatPrefsProvider
          value={prefs({ toolControl: "agent", trialCommands: true, agentSurface: MIXED_SURFACE })}
        >
          <EmbedComposerMenu kind="tools" onClose={vi.fn()} />
        </EmbedChatPrefsProvider>,
      );
      return {
        a: screen.getByRole("menuitem", { name: /search_content/ }),
        b: screen.getByRole("menuitem", { name: /list_connections/ }),
      };
    }

    it("a real mouse move over a second described row shows its description after a tap-open / tap-close", () => {
      mockHybrid();
      const { a, b } = renderTools();
      const tap = () => {
        fireEvent.pointerDown(a, { pointerType: "touch" });
        fireEvent.pointerUp(a, { pointerType: "touch" });
        fireEvent.mouseEnter(a);
        a.focus();
        fireEvent.click(a);
      };
      tap();
      expect(screen.getByText(DESC_A)).toBeTruthy();
      tap();
      expect(screen.queryByText(DESC_A)).toBeNull();

      // The mouse takes over: pointermove reports a mouse, not touch.
      fireEvent.pointerMove(b, { pointerType: "mouse", clientX: 30, clientY: 40 });
      fireEvent.mouseEnter(b, { clientX: 30, clientY: 40 });
      fireEvent.mouseMove(b, { clientX: 30, clientY: 40 });
      expect(screen.getByText(DESC_B)).toBeTruthy();
    });

    it("touch suppression ends with its short compatibility window even without another pointer event", () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      try {
        mockHybrid();
        const { a, b } = renderTools();
        fireEvent.pointerDown(a, { pointerType: "touch" });
        fireEvent.pointerUp(a, { pointerType: "touch" });
        // Compatibility mouse events right after the tap are not hover.
        fireEvent.mouseEnter(b);
        expect(screen.queryByText(DESC_B)).toBeNull();
        vi.setSystemTime(Date.now() + 2000);
        fireEvent.mouseLeave(b);
        fireEvent.mouseEnter(b);
        expect(screen.getByText(DESC_B)).toBeTruthy();
      } finally {
        vi.useRealTimers();
      }
    });

    it("a mouse click on a coarse-primary hybrid is a mouse click, not a touch toggle", () => {
      mockHybrid();
      const { a } = renderTools();
      fireEvent.mouseEnter(a);
      expect(screen.getByText(DESC_A)).toBeTruthy();
      fireEvent.pointerDown(a, { pointerType: "mouse" });
      fireEvent.click(a);
      // Touch would have stored a sticky open state; leaving must close it.
      fireEvent.mouseLeave(a);
      expect(screen.queryByText(DESC_A)).toBeNull();
    });
  });

  it("syncs roving DOM focus, cursor, and description on Arrow nav from a focused row, keeps composer focus otherwise, and supports Left/Escape", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const composer = document.createElement("textarea");
    document.querySelector(".aui-composer-root")?.appendChild(composer);
    const api = prefs({
      toolControl: "agent",
      trialCommands: true,
      paletteFromDraft: false,
      agentSurface: MIXED_SURFACE,
    });
    render(
      <EmbedChatPrefsProvider value={api}>
        <EmbedComposerMenu kind="tools" onClose={onClose} />
      </EmbedChatPrefsProvider>,
    );

    const rows = Array.from(
      document.querySelectorAll<HTMLElement>(
        "[data-embed-composer-menu] [data-slot='composer-menu-row']:not([data-composer-menu-back])",
      ),
    );
    // Order: [0] azure_ai_search (plain), [1] web_search_preview (desc), [2] synthetic-oem_mcp (desc), [3] list_connections (desc), ...
    expect(rows[0]?.getAttribute("data-cursor")).toBe("true");

    // 1. Navigating while composer is focused keeps DOM focus in the composer.
    composer.focus();
    expect(document.activeElement).toBe(composer);
    await user.keyboard("{ArrowDown}");
    expect(document.activeElement).toBe(composer);
    expect(rows[1]?.getAttribute("data-cursor")).toBe("true");
    expect(screen.queryByText("Search public web pages for current facts.")).toBeNull();

    // 2. Tab into a described tool row: activeElement, cursor, description, aria-describedby all align.
    const webSearch = screen.getByRole("menuitem", { name: /web_search_preview/ });
    const oemMcp = screen.getByRole("menuitem", { name: /synthetic-oem_mcp/ });
    await user.tab();
    // Skip Back button if it's the first tabbable inside the menu.
    if (document.activeElement?.hasAttribute("data-composer-menu-back")) {
      await user.tab();
    }
    expect(document.activeElement).toBe(webSearch);
    expect(webSearch.getAttribute("data-cursor")).toBe("true");
    const webDesc = screen.getByText("Search public web pages for current facts.");
    expect(webSearch.getAttribute("aria-describedby")).toBe(webDesc.id);

    // 3. ArrowDown from focused tool row moves DOM focus, cursor, and description to the next row.
    await user.keyboard("{ArrowDown}");
    expect(document.activeElement).toBe(oemMcp);
    expect(oemMcp.getAttribute("data-cursor")).toBe("true");
    expect(webSearch.getAttribute("data-cursor")).toBeNull();
    expect(screen.queryByText("Search public web pages for current facts.")).toBeNull();
    const mcpDesc = screen.getByText("Query backup catalogs and search indexed content.");
    expect(oemMcp.getAttribute("aria-describedby")).toBe(mcpDesc.id);

    // 4. ArrowUp moves DOM focus, cursor, and description back to web_search_preview.
    await user.keyboard("{ArrowUp}");
    expect(document.activeElement).toBe(webSearch);
    expect(webSearch.getAttribute("data-cursor")).toBe("true");
    expect(screen.getByText("Search public web pages for current facts.")).toBeTruthy();
    expect(screen.queryByText("Query backup catalogs and search indexed content.")).toBeNull();

    // 5. ArrowLeft returns to parent Settings menu and moves DOM focus to the active parent row.
    await user.keyboard("{ArrowLeft}");
    expect(screen.getByRole("menu", { name: "Settings" })).toBeTruthy();
    const activeParent = document.querySelector<HTMLElement>(
      "[data-embed-composer-menu] [data-slot='composer-menu-row'][data-cursor='true']",
    );
    expect(activeParent).not.toBeNull();
    expect(document.activeElement).toBe(activeParent);

    // 6. Escape closes the whole menu.
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
