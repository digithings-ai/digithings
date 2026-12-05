// @vitest-environment happy-dom
"use client";

import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

afterEach(() => {
  cleanup();
});
import {
  DEFAULT_EMBED_CHAT_PREFS,
  type AgentSurface,
  type EmbedChatPrefsApi,
} from "../stock/embed-chat-prefs";
import { DigichatComposerToolbar } from "./digichat-composer-toolbar";

// The context meter reads thread state through @assistant-ui/react. The
// provider chip does not depend on it; the meter only has to render.
const thread: { messages: unknown[] } = { messages: [] };
vi.mock("@assistant-ui/react", async () => {
  const actual = await vi.importActual<typeof import("@assistant-ui/react")>(
    "@assistant-ui/react",
  );
  return {
    ...actual,
    useAuiState: (selector: (state: unknown) => unknown) => selector({ thread }),
  };
});

afterEach(() => {
  thread.messages = [];
});

function prefsApi(over: Partial<EmbedChatPrefsApi> = {}): EmbedChatPrefsApi {
  const noop = () => {};
  return {
    prefs: { ...DEFAULT_EMBED_CHAT_PREFS },
    setWebSearch: noop,
    setDigisearch: noop,
    setVault: noop,
    setExtraTool: noop,
    extraToolOn: () => true,
    setMcpConfig: noop,
    removeMcpConfig: noop,
    setLanguage: noop,
    setToolbar: noop,
    setScrollbars: noop,
    setDensity: noop,
    setScroll: noop,
    setView: noop,
    setThinking: noop,
    setModel: noop,
    setEffort: noop,
    setSearchEngine: noop,
    reset: noop,
    tenantAllowsWeb: true,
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
    sessionKey: "test-session",
    openSettings: noop,
    openHelp: noop,
    openTools: noop,
    openMcp: noop,
    openByok: noop,
    openModels: noop,
    openEffort: noop,
    openSearchEngine: noop,
    openView: noop,
    openDensity: noop,
    openThinking: noop,
    openLanguage: noop,
    openSessions: noop,
    openArtifacts: noop,
    newThread: noop,
    compactThread: noop,
    undo: noop,
    redo: noop,
    ...over,
  };
}

describe("DigichatComposerToolbar provider chip (#4597)", () => {
  it("names the backend without a button when the BYOK preference is off", () => {
    // A tenant that cannot switch providers still says which backend serves
    // it — a Foundry tenant is served by `foundry`, not the house provider. The
    // name is a label: there is no provider menu to open.
    const { container } = render(
      <DigichatComposerToolbar
        prefs={prefsApi({ showByok: false, providerLabel: "openrouter" })}
      />,
    );
    expect(screen.queryByLabelText("Open provider menu")).toBeNull();
    expect(container.textContent).toContain("openrouter");
    // The name keeps its separator: the row still reads
    // "backend / MCP / tools / EN".
    expect(container.querySelectorAll(".aui-composer-meta-sep").length).toBeGreaterThan(0);
  });

  it("shows the backend the host named", () => {
    render(
      <DigichatComposerToolbar
        prefs={prefsApi({ showByok: true, providerLabel: "openrouter" })}
      />,
    );
    expect(screen.getByLabelText("Open provider menu").textContent).toBe(
      "openrouter",
    );
  });

  it("hides the provider chip when the host named no backend", () => {
    const { container } = render(
      <DigichatComposerToolbar prefs={prefsApi({ showByok: true })} />,
    );
    expect(screen.queryByLabelText("Open provider menu")).toBeNull();
    expect(container.querySelectorAll(".aui-composer-meta-sep")).toHaveLength(1);
  });

  it("never shows a blank backend name", () => {
    render(
      <DigichatComposerToolbar
        prefs={prefsApi({ showByok: true, providerLabel: "   " })}
      />,
    );
    expect(screen.queryByLabelText("Open provider menu")).toBeNull();
  });

  it("never starts the row with a separator when there is no model", () => {
    // A tenant with no model list (a Foundry agent) has no model chip, so the
    // row must not open with a dangling slash.
    const { container } = render(
      <DigichatComposerToolbar
        prefs={prefsApi({ showModels: false, providerLabel: "cheaperinference" })}
      />,
    );
    const row = container.querySelector('[data-slot="aui_composer-toolbar-inner"]');
    const first = row?.firstElementChild;
    expect(first?.className).not.toMatch(/aui-composer-meta-sep/);
    expect((row?.textContent ?? "").trim().startsWith("/")).toBe(false);
  });

  it("sizes the context meter without labeling that window as the selected model", () => {
    render(
      <DigichatComposerToolbar
        prefs={prefsApi({
          showModels: true,
          showContextMeter: true,
          prefs: { ...DEFAULT_EMBED_CHAT_PREFS, model: "" },
          meterModel: "deepseek/deepseek-v4.1-flash-1017",
        })}
      />,
    );
    expect(screen.getByLabelText("Open models").textContent).toBe("auto");
    expect(screen.getByRole("img", { name: /^Context / })).toBeTruthy();
  });

  it("hides the context meter unless the host enabled it", () => {
    const { container } = render(
      <DigichatComposerToolbar
        prefs={prefsApi({
          meterModel: "deepseek/deepseek-v4.1-flash-1017",
        })}
      />,
    );
    expect(container.querySelector(".aui-context-meter")).toBeNull();
  });

  it("sizes the bar to the turn model, not the session model", () => {
    render(
      <DigichatComposerToolbar
        prefs={prefsApi({
          showContextMeter: true,
          prefs: {
            ...DEFAULT_EMBED_CHAT_PREFS,
            model: "deepseek/deepseek-v4.1-flash-1017",
          },
          meterModel: "z-ai/glm-4.7-flash",
        })}
      />,
    );
    expect(screen.getByLabelText("Open models").textContent).toBe(
      "deepseek/deepseek-v4.1-flash-1017",
    );
    expect(screen.getByRole("img", { name: "Context 0 / 200.0k tokens" })).toBeTruthy();
  });

  it("gates the provider chip on its own preference, not the model chip's", () => {
    render(
      <DigichatComposerToolbar
        prefs={prefsApi({
          showByok: true,
          showModels: false,
          providerLabel: "openrouter",
        })}
      />,
    );
    expect(screen.getByLabelText("Open provider menu").textContent).toBe(
      "openrouter",
    );
  });
});

describe("DigichatComposerToolbar usage meter", () => {
  it("draws the gate's turn budget in place of the context meter", () => {
    const { container } = render(
      <DigichatComposerToolbar
        prefs={prefsApi({
          showContextMeter: true,
          meterModel: "deepseek/deepseek-v4.1-flash-1017",
          usage: { used: 1, limit: 3 },
        })}
      />,
    );
    expect(screen.getByTestId("embed-usage-meter")).toBeTruthy();
    // One meter in the slot, never two.
    expect(screen.queryByRole("img", { name: /^Context / })).toBeNull();
    expect(container.querySelectorAll(".aui-usage-meter")).toHaveLength(1);
  });

  it("keeps the context meter when the tenant has no gate", () => {
    render(
      <DigichatComposerToolbar
        prefs={prefsApi({
          showContextMeter: true,
          meterModel: "deepseek/deepseek-v4.1-flash-1017",
        })}
      />,
    );
    expect(screen.queryByTestId("embed-usage-meter")).toBeNull();
    expect(screen.getByRole("img", { name: /^Context / })).toBeTruthy();
  });

  it("falls back to the context meter when a gate reports no budget", () => {
    // A limit of 0 is not a meter; blanking the slot would hide the context
    // bar for a reading that means "no gate".
    render(
      <DigichatComposerToolbar
        prefs={prefsApi({
          showContextMeter: true,
          meterModel: "deepseek/deepseek-v4.1-flash-1017",
          usage: { used: 0, limit: 0 },
        })}
      />,
    );
    expect(screen.queryByTestId("embed-usage-meter")).toBeNull();
    expect(screen.getByRole("img", { name: /^Context / })).toBeTruthy();
  });
});

describe("DigichatComposerToolbar tool count (#tool-contract)", () => {
  // The count is derived from the same expansion `/tools` renders, so a row a
  // deployment broke down into tools is counted as those tools and a house row
  // it did not break down is counted as the built-in pair the menu lists.
  const tickets = {
    id: "tickets",
    tools: [
      { id: "tickets_search" },
      { id: "tickets_list" },
      { id: "tickets_get" },
      { id: "tickets_report" },
      { id: "tickets_aggregate" },
    ],
  };

  const tenantbPrefs = (over: Partial<EmbedChatPrefsApi> = {}) =>
    prefsApi({
      hasDigisearch: true,
      hasVault: true,
      mcpServers: [tickets, { id: "digisearch" }, { id: "digivault" }],
      ...over,
    });

  it("counts the built-in pair the menu lists, not one bare server", () => {
    render(<DigichatComposerToolbar prefs={tenantbPrefs()} />);
    // 5 ticket tools + 2 digisearch built-ins + 2 digivault built-ins.
    expect(screen.getByLabelText("Open tools").textContent).toBe("9 tools");
    expect(screen.getByLabelText("Open MCP servers").textContent).toBe("3 MCPs");
  });

  it("does not count the tools of a row that is switched off", () => {
    render(
      <DigichatComposerToolbar
        prefs={tenantbPrefs({
          prefs: {
            ...DEFAULT_EMBED_CHAT_PREFS,
            extra: { ...DEFAULT_EMBED_CHAT_PREFS.extra, tickets: false },
          },
          extraToolOn: (id) => id !== "tickets",
        })}
      />,
    );
    expect(screen.getByLabelText("Open tools").textContent).toBe("4 tools");
    expect(screen.getByLabelText("Open MCP servers").textContent).toBe("2 MCPs");
  });

  it("does not count a house row whose switch is off", () => {
    render(
      <DigichatComposerToolbar prefs={tenantbPrefs({ hasDigisearch: false })} />,
    );
    expect(screen.getByLabelText("Open tools").textContent).toBe("7 tools");
    expect(screen.getByLabelText("Open MCP servers").textContent).toBe("2 MCPs");
  });
});

describe("DigichatComposerToolbar agent surface (synthetic-oem chat surface)", () => {
  // The facts left of the spacer, as a reader sees them (the gap is CSS).
  const row = (container: HTMLElement) => {
    const inner = container.querySelector('[data-slot="aui_composer-toolbar-inner"]');
    const parts: string[] = [];
    for (const el of Array.from(inner?.children ?? [])) {
      if (el.classList.contains("aui-composer-meta-spacer")) break;
      parts.push(el.textContent?.trim() ?? "");
    }
    return parts.join(" ");
  };

  const website: AgentSurface = {
    agent: "digichat-dev",
    model: "gpt-5-mini",
    tools: [
      { kind: "azure_ai_search", label: "azure_ai_search" },
      { kind: "web_search", label: "web_search", detail: "synthetic-oem.stream" },
    ],
    mcp: [],
  };
  const chatOnly: AgentSurface = {
    agent: "digichat-dev",
    model: "gpt-5-mini",
    tools: [{ kind: "web_search", label: "web_search", detail: "digithings.ai" }],
    mcp: [],
  };
  const everything: AgentSurface = {
    ...chatOnly,
    mcp: [
      {
        label: "synthetic-oem",
        host: "synthetic-oem-dev-mcp.azurewebsites.net",
        tools: ["list_connections", "search_content", "get_item"],
      },
    ],
  };

  const foundry = (over: Partial<EmbedChatPrefsApi> = {}) =>
    prefsApi({
      showModels: false,
      agentLabel: "digichat-dev",
      providerLabel: "foundry",
      ...over,
    });

  it("reads agent / provider / tools / MCP / language, in that order", () => {
    const { container } = render(
      <DigichatComposerToolbar prefs={foundry({ agentSurface: everything })} />,
    );
    expect(row(container)).toBe("digichat-dev / foundry / 4 tools / 1 MCP / EN");
  });

  it("names the agent as plain text, never a control", () => {
    render(<DigichatComposerToolbar prefs={foundry()} />);
    const agent = screen.getByText("digichat-dev");
    expect(agent.tagName).toBe("SPAN");
    expect(screen.queryByLabelText("Open models")).toBeNull();
    // The provider is a label too: synthetic-oem has no BYOK.
    expect(screen.getByText("foundry").tagName).toBe("SPAN");
    expect(screen.queryByLabelText("Open provider menu")).toBeNull();
  });

  it("keeps the model chip where the model is user-selectable", () => {
    const { container } = render(
      <DigichatComposerToolbar prefs={foundry({ showModels: true })} />,
    );
    expect(screen.getByLabelText("Open models")).toBeTruthy();
    expect(row(container)).not.toContain("digichat-dev");
  });

  it("counts the website agent's tools and shows no MCP", () => {
    const { container } = render(
      <DigichatComposerToolbar prefs={foundry({ agentSurface: website })} />,
    );
    expect(screen.getByLabelText("Open tools").textContent).toBe("2 tools");
    expect(screen.queryByLabelText("Open MCP servers")).toBeNull();
    expect(row(container)).toBe("digichat-dev / foundry / 2 tools / EN");
  });

  it("reads 1 tool for the ChatOnly trial", () => {
    const { container } = render(
      <DigichatComposerToolbar prefs={foundry({ agentSurface: chatOnly })} />,
    );
    expect(row(container)).toBe("digichat-dev / foundry / 1 tool / EN");
  });

  it("counts an MCP without an allowlist as one tool and one server", () => {
    const { container } = render(
      <DigichatComposerToolbar
        prefs={foundry({
          agentSurface: { ...chatOnly, mcp: [{ label: "synthetic-oem", tools: [] }] },
        })}
      />,
    );
    expect(row(container)).toBe("digichat-dev / foundry / 2 tools / 1 MCP / EN");
  });

  it("opens the read-only lists from the counts", () => {
    const openTools = vi.fn();
    const openMcp = vi.fn();
    render(
      <DigichatComposerToolbar
        prefs={foundry({ agentSurface: everything, openTools, openMcp })}
      />,
    );
    screen.getByLabelText("Open tools").click();
    screen.getByLabelText("Open MCP servers").click();
    expect(openTools).toHaveBeenCalledTimes(1);
    expect(openMcp).toHaveBeenCalledTimes(1);
  });

  it("shows provider and language only when the surface did not load", () => {
    // The host names the agent from the surface, so no surface is no agent.
    const { container } = render(
      <DigichatComposerToolbar prefs={foundry({ agentLabel: undefined })} />,
    );
    expect(row(container)).toBe("foundry / EN");
    expect(container.textContent ?? "").not.toMatch(/error|unavailable/i);
  });

  it("prefers the agent surface over the config-derived rows", () => {
    render(
      <DigichatComposerToolbar
        prefs={foundry({
          agentSurface: chatOnly,
          mcpServers: [{ id: "tickets", tools: [{ id: "a" }, { id: "b" }] }],
        })}
      />,
    );
    expect(screen.getByLabelText("Open tools").textContent).toBe("1 tool");
    expect(screen.queryByLabelText("Open MCP servers")).toBeNull();
  });

  it("prints the turns counter for the website gate", () => {
    render(
      <DigichatComposerToolbar
        prefs={foundry({
          agentSurface: website,
          showContextMeter: true,
          meterModel: "gpt-5-mini",
          usage: { used: 2, limit: 5, label: "free questions" },
        })}
      />,
    );
    expect(screen.getByTestId("embed-usage-text").textContent).toBe("2 / 5 free questions");
    expect(screen.getByTestId("embed-usage-meter")).toBeTruthy();
    expect(screen.queryByRole("img", { name: /^Context / })).toBeNull();
  });

  it("hides the agent's context meter until a turn reports usage", () => {
    const { container } = render(
      <DigichatComposerToolbar
        prefs={foundry({ agentSurface: chatOnly, showContextMeter: true, meterModel: "gpt-5-mini" })}
      />,
    );
    expect(container.querySelector(".aui-context-meter")).toBeNull();
  });

  it("sizes the agent's context meter to its model once usage arrives", () => {
    thread.messages = [
      { metadata: { custom: { model: "gpt-5-mini-2025-08-07", usage: { inputTokens: 1200 } } } },
    ];
    render(
      <DigichatComposerToolbar
        prefs={foundry({ agentSurface: chatOnly, showContextMeter: true, meterModel: "gpt-5-mini" })}
      />,
    );
    expect(screen.getByRole("img", { name: "Context 1.2k / 400.0k tokens" })).toBeTruthy();
  });

  it("updates on each trial reply and hides a stale reading when usage is missing", () => {
    const prefs = foundry({
      agentSurface: chatOnly, showContextMeter: true, meterModel: "gpt-5-mini", trialCommands: true,
    });
    const report = (inputTokens: number) => ({
      role: "assistant", metadata: { custom: { usage: { inputTokens } } },
    });
    thread.messages = [report(1200)];
    const ui = render(<DigichatComposerToolbar prefs={prefs} />);
    expect(screen.getByRole("img", { name: "Context 1.2k / 400.0k tokens" })).toBeTruthy();
    thread.messages = [report(1200), report(2200)];
    ui.rerender(<DigichatComposerToolbar prefs={prefs} />);
    expect(screen.getByRole("img", { name: "Context 2.2k / 400.0k tokens" })).toBeTruthy();
    thread.messages = [...thread.messages, { role: "assistant" }];
    ui.rerender(<DigichatComposerToolbar prefs={prefs} />);
    expect(screen.queryByRole("img", { name: /^Context / })).toBeNull();
  });

});
