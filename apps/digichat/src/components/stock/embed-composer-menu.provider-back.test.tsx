// @vitest-environment happy-dom
"use client";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { EmbedComposerMenu } from "./embed-composer-menu";
import {
  DEFAULT_EMBED_CHAT_PREFS,
  EmbedChatPrefsProvider,
  type EmbedChatPrefsApi,
} from "@digithings-ai/ui/chat/stock";
import type { ByokPingResult } from "@/lib/byok-ping";

type Deferred<T> = {
  promise: Promise<T>;
  resolve: (value: T) => void;
};

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

const pingMock = vi.fn();

vi.mock("@/lib/byok-ping", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/byok-ping")>();
  return {
    ...actual,
    pingByokKey: (...args: unknown[]) => pingMock(...args),
  };
});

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
    showByok: true,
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
    ...over,
  };
}

describe("EmbedComposerMenu provider async request invalidation", () => {
  beforeEach(() => {
    pingMock.mockReset();
    const wrap = document.createElement("div");
    wrap.setAttribute("data-provider-test-host", "true");
    wrap.setAttribute("data-thread-skin", "digichat");
    wrap.innerHTML = `<div class="aui-composer-root"></div>`;
    document.body.appendChild(wrap);
  });

  afterEach(() => {
    document.querySelector("[data-provider-test-host]")?.remove();
  });

  it("ignores a pending key activation when the user presses Back before it resolves", async () => {
    const user = userEvent.setup();
    const pending = deferred<ByokPingResult>();
    pingMock.mockReturnValueOnce(pending.promise);
    const onActivateProvider = vi.fn();
    const onClose = vi.fn();

    render(
      <EmbedChatPrefsProvider value={prefs()}>
        <EmbedComposerMenu
          kind="provider"
          providerSeed="openai"
          onActivateProvider={onActivateProvider}
          onClose={onClose}
        />
      </EmbedChatPrefsProvider>,
    );

    await screen.findByRole("dialog", { name: "/provider" });
    const keyInput = document.querySelector<HTMLInputElement>("input[type='password']");
    expect(keyInput).not.toBeNull();
    await user.type(keyInput!, "sk-test-valid-key-1234567890");
    await user.keyboard("{Enter}");
    expect(pingMock).toHaveBeenCalledTimes(1);

    // Press Back while the activation ping is still in flight.
    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByRole("menu", { name: "/provider" })).toBeTruthy();

    // Now the abandoned activation resolves successfully.
    await act(async () => {
      pending.resolve({ ok: true });
      await pending.promise;
    });

    expect(onActivateProvider).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByRole("menu", { name: "/provider" })).toBeTruthy();
  });

  it("ignores a pending model lookup after Back and switching to another provider", async () => {
    const user = userEvent.setup();
    const firstLookup = deferred<ByokPingResult>();
    pingMock.mockReturnValueOnce(firstLookup.promise);
    const onActivateProvider = vi.fn();
    const onClose = vi.fn();

    render(
      <EmbedChatPrefsProvider value={prefs()}>
        <EmbedComposerMenu
          kind="provider"
          providerSeed="anthropic"
          onActivateProvider={onActivateProvider}
          onClose={onClose}
        />
      </EmbedChatPrefsProvider>,
    );

    await screen.findByRole("dialog", { name: "/provider" });
    const keyInput = document.querySelector<HTMLInputElement>("input[type='password']");
    expect(keyInput).not.toBeNull();
    await user.type(keyInput!, "sk-ant-valid-key-1234567890");
    await user.keyboard("{Enter}");
    expect(pingMock).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("menu", { name: "/provider" })).toBeTruthy();

    // Back from provider-model (ArrowLeft) returns to the provider list.
    await user.keyboard("{ArrowLeft}");
    expect(screen.getByRole("menu", { name: "/provider" })).toBeTruthy();

    // Switch to another provider (xai) and submit its key to open its model list.
    await user.click(screen.getByRole("menuitemradio", { name: /\/xai/i }));
    const xaiKeyInput = document.querySelector<HTMLInputElement>("input[type='password']");
    expect(xaiKeyInput).not.toBeNull();
    await user.type(xaiKeyInput!, "xai-valid-key-1234567890");
    await user.keyboard("{Enter}");
    expect(screen.getAllByText("grok-4.3").length).toBeGreaterThan(0);

    // Resolve the first (abandoned anthropic) lookup with a sentinel model.
    await act(async () => {
      firstLookup.resolve({
        ok: true,
        models: [{ id: "stale-anthropic-model", label: "Stale Anthropic Model" }],
      });
      await firstLookup.promise;
    });

    // The second provider's model list must NOT receive the stale model.
    expect(screen.queryByText("Stale Anthropic Model")).toBeNull();
    expect(screen.getAllByText("grok-4.3").length).toBeGreaterThan(0);
    expect(onActivateProvider).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("ignores a pending key activation when Escape dismisses the menu", async () => {
    const user = userEvent.setup();
    const pending = deferred<ByokPingResult>();
    pingMock.mockReturnValueOnce(pending.promise);
    const onActivateProvider = vi.fn();
    const onClose = vi.fn();

    render(
      <EmbedChatPrefsProvider value={prefs()}>
        <EmbedComposerMenu
          kind="provider"
          providerSeed="openai"
          onActivateProvider={onActivateProvider}
          onClose={onClose}
        />
      </EmbedChatPrefsProvider>,
    );

    await screen.findByRole("dialog", { name: "/provider" });
    const keyInput = document.querySelector<HTMLInputElement>("input[type='password']");
    await user.type(keyInput!, "sk-test-valid-key-1234567890");
    await user.keyboard("{Enter}");
    expect(pingMock).toHaveBeenCalledTimes(1);

    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);

    await act(async () => {
      pending.resolve({ ok: true });
      await pending.promise;
    });

    expect(onActivateProvider).not.toHaveBeenCalled();
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
