// @vitest-environment happy-dom
"use client";

/**
 * Keyboard + composer contract of the command menu (trial and stock hosts).
 *
 * The menu is driven by the composer text: a pane command plus a space is that
 * pane, `/` is the root list. The harness below reproduces that loop with the
 * same `paletteFrame`/`applyPaletteFrame` the skin uses, so a row that writes
 * the composer really does move the menu, exactly as in the browser.
 */

import { useEffect, useRef, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { EmbedComposerMenu, type ComposerMenuKind } from "./embed-composer-menu";
import {
  DEFAULT_EMBED_CHAT_PREFS,
  EmbedChatPrefsProvider,
  type EmbedChatPrefsApi,
} from "@digithings-ai/ui/chat/stock";
import {
  applyPaletteFrame,
  paletteFrame,
  type PaletteKind,
} from "@digithings-ai/ui/digichat-ui";

function basePrefs(over: Partial<EmbedChatPrefsApi> = {}): EmbedChatPrefsApi {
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
    ...over,
  };
}

function mountHost() {
  const wrap = document.createElement("div");
  wrap.setAttribute("data-thread-skin", "digichat");
  wrap.innerHTML = `<div class="aui-composer-root"></div>`;
  document.body.appendChild(wrap);
}

type Spies = Partial<EmbedChatPrefsApi> & { onClose: () => void };

/**
 * Composer text, palette sync and menu, wired the way `useSkinSlashPalette`
 * and the prefs host wire them. `initialKind` is a button-opened menu.
 */
function Host({
  trial,
  initialDraft,
  initialKind = null,
  spies,
}: {
  trial: boolean;
  initialDraft: string;
  initialKind?: ComposerMenuKind | null;
  spies: Spies;
}) {
  const [draft, setDraft] = useState(initialDraft);
  const [kind, setKind] = useState<ComposerMenuKind | null>(initialKind);
  const [query, setQuery] = useState("");
  const [fromDraft, setFromDraft] = useState(false);
  const prev = useRef<PaletteKind>("closed");
  const { onClose, ...overrides } = spies;

  useEffect(() => {
    const frame = paletteFrame(draft);
    const before = prev.current;
    const next = applyPaletteFrame(before, frame);
    prev.current = next.kind;
    let sync = next;
    if (trial && frame.kind === "commands") {
      sync = { kind: "commands", menu: "settings", filter: frame.filter };
    } else if (trial && before === "commands" && frame.kind === "closed") {
      sync = { kind: "closed", menu: "close", filter: "" };
    }
    setQuery(sync.filter);
    setFromDraft(sync.kind !== "closed");
    if (sync.menu === "close") setKind(null);
    else if (sync.menu !== "keep") setKind(sync.menu as ComposerMenuKind);
  }, [draft, trial]);

  const api = basePrefs({
    trialCommands: trial,
    paletteQuery: query,
    paletteFromDraft: fromDraft,
    composerDraftBound: true,
    setComposerDraft: setDraft,
    ...overrides,
  });

  return (
    <EmbedChatPrefsProvider value={api}>
      <textarea aria-label="Message" value={draft} onChange={(e) => setDraft(e.target.value)} />
      {kind ? (
        <EmbedComposerMenu
          kind={kind}
          onClose={() => {
            onClose();
            setKind(null);
          }}
        />
      ) : null}
    </EmbedChatPrefsProvider>
  );
}

const draftValue = () => (screen.getByLabelText("Message") as HTMLTextAreaElement).value;
const menuTitle = () => screen.queryByRole("menu")?.getAttribute("aria-label") ?? null;
const rowEls = () =>
  Array.from(
    document.querySelectorAll<HTMLElement>(
      "[data-embed-composer-menu] [data-slot='composer-menu-row']:not([data-composer-menu-back])",
    ),
  );
const cursorIndex = () => rowEls().findIndex((row) => row.getAttribute("data-cursor") === "true");
const cursorLabel = () => rowEls()[cursorIndex()]?.textContent ?? "";

function trialHost(draft: string, spies: Partial<Spies> = {}) {
  const onClose = vi.fn();
  render(<Host trial initialDraft={draft} spies={{ onClose, ...spies }} />);
  return { onClose };
}

describe("command menu keyboard (trial, draft-driven)", () => {
  beforeEach(mountHost);
  afterEach(() => {
    document.body.replaceChildren();
  });

  it("ArrowDown/ArrowUp cycle the ROOT list without opening a submenu, and wrap", async () => {
    const user = userEvent.setup();
    trialHost("/");
    expect(menuTitle()).toBe("Settings");
    const count = rowEls().length;
    expect(count).toBeGreaterThan(3);
    expect(cursorIndex()).toBe(0);

    // Down once: the cursor moves to the next root row. It must not enter
    // that row's submenu (a pane draft such as `/language ` would).
    await user.keyboard("{ArrowDown}");
    expect(cursorIndex()).toBe(1);
    expect(menuTitle()).toBe("Settings");
    expect(draftValue()).toBe("/");

    // Down through the whole list: still root, wraps to the first row.
    for (let i = 1; i < count; i++) await user.keyboard("{ArrowDown}");
    expect(cursorIndex()).toBe(0);
    expect(menuTitle()).toBe("Settings");

    // Up from the first row wraps to the last; up again walks back.
    await user.keyboard("{ArrowUp}");
    expect(cursorIndex()).toBe(count - 1);
    await user.keyboard("{ArrowUp}");
    expect(cursorIndex()).toBe(count - 2);
    expect(menuTitle()).toBe("Settings");
    expect(draftValue()).toBe("/");
  });

  it("ArrowDown/ArrowUp wrap inside a submenu and keep it open", async () => {
    const user = userEvent.setup();
    trialHost("/view ");
    expect(menuTitle()).toBe("/view");
    const count = rowEls().length;
    expect(count).toBe(3);
    const start = cursorIndex();
    for (let i = 0; i < count; i++) await user.keyboard("{ArrowDown}");
    expect(cursorIndex()).toBe(start);
    await user.keyboard("{ArrowUp}");
    expect(cursorIndex()).toBe((start - 1 + count) % count);
    await user.keyboard("{ArrowUp}{ArrowUp}");
    expect(cursorIndex()).toBe((start - 3 + count * 2) % count);
    expect(menuTitle()).toBe("/view");
  });

  it("ArrowRight enters the focused submenu; ArrowLeft returns to the parent", async () => {
    const user = userEvent.setup();
    trialHost("/");
    const rows = rowEls();
    const language = rows.findIndex((row) => row.textContent?.startsWith("/language"));
    expect(language).toBeGreaterThanOrEqual(0);
    for (let i = 0; i < language; i++) await user.keyboard("{ArrowDown}");
    expect(cursorLabel()).toMatch(/^\/language/);

    await user.keyboard("{ArrowRight}");
    expect(menuTitle()).toBe("/language");
    expect(draftValue()).toBe("/language ");

    await user.keyboard("{ArrowLeft}");
    expect(menuTitle()).toBe("Settings");
    expect(draftValue()).toBe("/");
  });

  it("ArrowLeft at the root is a no-op: the menu stays open and the text stays", async () => {
    const user = userEvent.setup();
    const { onClose } = trialHost("/");
    await user.keyboard("{ArrowLeft}{ArrowLeft}");
    expect(onClose).not.toHaveBeenCalled();
    expect(menuTitle()).toBe("Settings");
    expect(draftValue()).toBe("/");
  });

  it("ArrowRight on /scrollbar and /toolbar enters their submenus; Enter picks a value (B2)", async () => {
    const user = userEvent.setup();
    const setScrollbars = vi.fn();
    const setToolbar = vi.fn();
    const { onClose } = trialHost("/", { setScrollbars, setToolbar });

    // /scrollbar opens submenu listing always / auto; no inline cycling
    const scrollbar = rowEls().findIndex((row) => /\/scrollbar/.test(row.textContent ?? ""));
    expect(scrollbar).toBeGreaterThan(0);
    for (let i = 0; i < scrollbar; i++) await user.keyboard("{ArrowDown}");
    await user.keyboard("{ArrowRight}");
    expect(setScrollbars).not.toHaveBeenCalled();
    expect(menuTitle()).toBe("/scrollbar");
    expect(draftValue()).toBe("/scrollbar ");
    await user.keyboard("{ArrowDown}{Enter}");
    expect(setScrollbars).toHaveBeenCalledWith("auto");
    expect(onClose).not.toHaveBeenCalled();

    // Back to root, then /toolbar opens submenu listing on / off
    await user.keyboard("{ArrowLeft}");
    expect(menuTitle()).toBe("Settings");
    const toolbar = rowEls().findIndex((row) => /\/toolbar/.test(row.textContent ?? ""));
    expect(toolbar).toBeGreaterThan(0);
    const startIdx = cursorIndex();
    const steps = (toolbar - startIdx + rowEls().length) % rowEls().length;
    for (let i = 0; i < steps; i++) await user.keyboard("{ArrowDown}");
    await user.keyboard("{ArrowRight}");
    expect(setToolbar).not.toHaveBeenCalled();
    expect(menuTitle()).toBe("/toolbar");
    expect(draftValue()).toBe("/toolbar ");
    await user.keyboard("{ArrowDown}{Enter}");
    expect(setToolbar).toHaveBeenCalledWith(false);
    expect(onClose).not.toHaveBeenCalled();
    expect(draftValue()).toBe("/toolbar off");
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(draftValue()).toBe("");
  });

  it("keeps aria roles on the cursor row: menu, menuitems, one data-cursor row", async () => {
    const user = userEvent.setup();
    trialHost("/");
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("menu", { name: "Settings" })).toBeTruthy();
    for (const row of rowEls()) {
      expect(["menuitem", "menuitemcheckbox", "menuitemradio"]).toContain(row.getAttribute("role"));
    }
    expect(rowEls().filter((row) => row.getAttribute("data-cursor") === "true")).toHaveLength(1);
  });

  it("keeps selection on the toggled row when a layout shift fires mouseenter under a stationary pointer (B1)", async () => {
    const user = userEvent.setup();
    const setScroll = vi.fn();
    trialHost("/", { setScroll });
    const rows = rowEls();
    const viewRow = rows.find((row) => /\/view/.test(row.textContent ?? ""))!;
    const densityRow = rows.find((row) => /\/density/.test(row.textContent ?? ""))!;
    const scrollIndex = rows.findIndex((row) => /\/scroll\s/.test(row.textContent ?? ""));
    expect(viewRow).toBeTruthy();
    expect(densityRow).toBeTruthy();
    expect(scrollIndex).toBeGreaterThan(0);

    // Mouse moves onto /view at (400, 550)
    fireEvent.mouseEnter(viewRow, { clientX: 400, clientY: 550 });
    fireEvent.mouseMove(viewRow, { clientX: 400, clientY: 550 });
    expect(cursorLabel()).toMatch(/\/view/);

    // Keyboard arrows move to /scroll and toggle it
    const viewIndex = rows.indexOf(viewRow);
    const steps = (scrollIndex - viewIndex + rows.length) % rows.length;
    for (let i = 0; i < steps; i++) await user.keyboard("{ArrowDown}");
    expect(cursorLabel()).toMatch(/\/scroll/);
    await user.keyboard("{ArrowRight}");
    expect(setScroll).toHaveBeenCalledTimes(1);

    // Layout shift slides /density under the stationary pointer at (400, 550):
    // entry and the browser's synthetic same-position mousemove are not movement.
    fireEvent.mouseEnter(densityRow, { clientX: 400, clientY: 550 });
    fireEvent.mouseMove(densityRow, { clientX: 400, clientY: 550 });
    expect(cursorLabel()).toMatch(/\/scroll/);

    // Real pointer movement to new coordinates resumes hover selection
    fireEvent.mouseMove(densityRow, { clientX: 410, clientY: 555 });
    expect(cursorLabel()).toMatch(/\/density/);
  });

  it("takes over on the first real mouse movement into a row after keyboard nav with no prior mouse coordinates", async () => {
    const user = userEvent.setup();
    trialHost("/");
    const rows = rowEls();
    const target = rows.find((row) => /\/density/.test(row.textContent ?? ""))!;
    expect(target).toBeTruthy();
    await user.keyboard("{ArrowDown}");
    const before = cursorLabel();
    expect(before).not.toMatch(/\/density/);

    // Browsers can fire mouseenter before the first mousemove; entry alone is not movement.
    fireEvent.mouseEnter(target, { clientX: 300, clientY: 200 });
    expect(cursorLabel()).toBe(before);
    // The real movement over the row is what takes the cursor over.
    fireEvent.mouseMove(target, { clientX: 300, clientY: 200 });
    expect(cursorLabel()).toMatch(/\/density/);
  });

  it("takes over on a first-ever mouse movement when no position is known", async () => {
    const user = userEvent.setup();
    trialHost("/");
    const target = rowEls().find((row) => /\/density/.test(row.textContent ?? ""))!;
    await user.keyboard("{ArrowDown}");
    fireEvent.mouseMove(target, { clientX: 300, clientY: 200 });
    expect(cursorLabel()).toMatch(/\/density/);
  });

  it("does not take over on repeated same-coordinate mouseenter, and not after a click followed by layout change", async () => {
    const user = userEvent.setup();
    trialHost("/");
    const rows = rowEls();
    const a = rows.find((row) => /\/density/.test(row.textContent ?? ""))!;
    const b = rows.find((row) => /\/view/.test(row.textContent ?? ""))!;
    fireEvent.mouseMove(a, { clientX: 100, clientY: 120 });
    expect(cursorLabel()).toMatch(/\/density/);
    await user.keyboard("{ArrowDown}");
    const kb = cursorLabel();
    expect(kb).not.toMatch(/\/density/);
    // layout shift: same coordinates, twice
    fireEvent.mouseEnter(b, { clientX: 100, clientY: 120 });
    fireEvent.mouseEnter(a, { clientX: 100, clientY: 120 });
    fireEvent.mouseMove(a, { clientX: 100, clientY: 120 });
    expect(cursorLabel()).toBe(kb);

    // A real click after the mouse owned the cursor, then a reflow under it.
    fireEvent.pointerDown(b, { pointerType: "mouse", clientX: 100, clientY: 120 });
    fireEvent.mouseEnter(a, { clientX: 100, clientY: 120 });
    fireEvent.mouseMove(a, { clientX: 100, clientY: 120 });
    expect(cursorLabel()).toBe(kb);
    // Real movement afterwards resumes hover selection.
    fireEvent.mouseMove(a, { clientX: 140, clientY: 150 });
    expect(cursorLabel()).toMatch(/\/density/);
  });

  it("a wheel scroll under a stationary pointer does not move the cursor; real movement afterwards does", async () => {
    const user = userEvent.setup();
    trialHost("/");
    const rows = rowEls();
    const a = rows.find((row) => /\/density/.test(row.textContent ?? ""))!;
    const b = rows.find((row) => /\/view/.test(row.textContent ?? ""))!;
    // Mouse owns the cursor on /density, then the keyboard moves it away.
    fireEvent.mouseMove(a, { clientX: 220, clientY: 260 });
    await user.keyboard("{ArrowDown}");
    const kb = cursorLabel();
    expect(kb).not.toMatch(/\/density/);
    // Wheel ticks at the resting position scroll /view (and /density) under it.
    fireEvent.wheel(b, { clientX: 220, clientY: 260, deltaY: 40 });
    fireEvent.mouseEnter(b, { clientX: 220, clientY: 260 });
    fireEvent.mouseMove(b, { clientX: 220, clientY: 260 });
    expect(cursorLabel()).toBe(kb);
    // A scroll with no wheel (scrollbar / momentum) settles the same way.
    fireEvent.scroll(b);
    fireEvent.mouseMove(a, { clientX: 220, clientY: 260 });
    expect(cursorLabel()).toBe(kb);
    // Real movement afterwards takes the cursor.
    fireEvent.mouseMove(a, { clientX: 232, clientY: 270 });
    expect(cursorLabel()).toMatch(/\/density/);
  });

  it("takes over on the first real mouse movement after a coordinate-free scroll with no prior pointer position", () => {
    // Open a long pane from the keyboard before any mouse position is known.
    trialHost("/language ");
    expect(menuTitle()).toBe("/language");
    const rows = rowEls();
    expect(rows.length).toBeGreaterThan(3);
    const body = document.querySelector<HTMLElement>(".dc-composer-menu-body")!;
    expect(body).toBeTruthy();
    const initialIndex = cursorIndex();
    const otherIndex = initialIndex === 0 ? 1 : 0;
    const otherRow = rows[otherIndex]!;

    // Selected row scrolls into view (coordinate-free scroll event) while no
    // mouse coordinates have been recorded yet.
    fireEvent.scroll(body);
    // Entry alone still must not move the cursor.
    fireEvent.mouseEnter(otherRow, { clientX: 240, clientY: 180 });
    expect(cursorIndex()).toBe(initialIndex);

    // One genuine mousemove onto another row within 150 ms must take over.
    fireEvent.mouseMove(otherRow, { clientX: 241, clientY: 180 });
    expect(cursorIndex()).toBe(otherIndex);
  });

  it("treats viewport (0,0) as a real pointer position, not a sentinel", async () => {
    const user = userEvent.setup();
    trialHost("/");
    const rows = rowEls();
    const a = rows.find((row) => /\/density/.test(row.textContent ?? ""))!;
    const b = rows.find((row) => /\/view/.test(row.textContent ?? ""))!;
    // A click at the origin arms the guard like any other position...
    fireEvent.pointerDown(b, { pointerType: "mouse", clientX: 0, clientY: 0 });
    await user.keyboard("{ArrowDown}");
    const kb = cursorLabel();
    fireEvent.mouseEnter(a, { clientX: 0, clientY: 0 });
    fireEvent.mouseMove(a, { clientX: 0, clientY: 0 });
    expect(cursorLabel()).toBe(kb);
    // ...and moving off it takes over.
    fireEvent.mouseMove(a, { clientX: 5, clientY: 5 });
    expect(cursorLabel()).toMatch(/\/density/);
  });
});

describe("ambiguous /theme alias needs a deliberate choice", () => {
  beforeEach(mountHost);
  afterEach(() => {
    document.body.replaceChildren();
  });

  const themes = ["datatap-light", "datatap-dark"];

  it("Enter on `/theme datatap` keeps the picker open and picks nothing; arrow then Enter picks", async () => {
    const user = userEvent.setup();
    trialHost("/theme datatap", { themes });
    expect(menuTitle()).toBe("/theme");
    expect(rowEls()).toHaveLength(2);
    expect(cursorIndex()).toBe(-1);

    await user.keyboard("{Enter}");
    expect(menuTitle()).toBe("/theme");
    expect(draftValue()).toBe("/theme datatap");
    expect(cursorIndex()).toBe(-1);

    await user.keyboard("{ArrowDown}");
    expect(cursorIndex()).toBe(0);
    await user.keyboard("{Enter}");
    // The arrow echoes the highlighted option into the draft; Enter commits it.
    expect(draftValue()).toMatch(/^\/theme datatap (light|dark)$/);
  });

  it("a unique exact id still selects its own row immediately", async () => {
    trialHost("/theme datatap-dark", { themes });
    expect(menuTitle()).toBe("/theme");
    expect(cursorLabel()).toMatch(/datatap-dark/);
  });
});

describe("keyboard focus never falls to document.body when its element unmounts", () => {
  beforeEach(mountHost);
  afterEach(() => {
    document.body.replaceChildren();
  });

  // Production: the composer input and the portalled menu share .aui-composer-root.
  function focusHost(draft: string) {
    const onClose = vi.fn();
    const container = document.querySelector<HTMLElement>(".aui-composer-root")!;
    render(<Host trial initialDraft={draft} spies={{ onClose }} />, { container });
    return { onClose };
  }

  const menuEl = () => document.querySelector<HTMLElement>("[data-embed-composer-menu]");
  const focusInMenu = () => {
    const active = document.activeElement;
    return !!active && !!menuEl()?.contains(active);
  };

  it("Enter on a branch row after Tab leaves focus inside the new pane", async () => {
    const user = userEvent.setup();
    focusHost("/");
    screen.getByLabelText("Message").focus();
    await user.tab();
    expect(focusInMenu()).toBe(true);
    expect(menuTitle()).toBe("Settings");
    await user.keyboard("{Enter}");
    // The root row unmounted when the pane changed; focus must follow it.
    expect(menuTitle()).not.toBe("Settings");
    expect(document.activeElement).not.toBe(document.body);
    expect(focusInMenu()).toBe(true);
  });

  it("Enter on Back (via its click) leaves focus in the parent pane", async () => {
    const user = userEvent.setup();
    focusHost("/language ");
    expect(menuTitle()).not.toBe("Settings");
    const back = document.querySelector<HTMLElement>("[data-composer-menu-back]");
    expect(back).toBeTruthy();
    back!.focus();
    await user.keyboard("{Enter}");
    expect(menuTitle()).toBe("Settings");
    expect(document.activeElement).not.toBe(document.body);
    expect(focusInMenu()).toBe(true);
  });

  it("Escape with focus inside the menu returns focus to the composer", async () => {
    const user = userEvent.setup();
    const { onClose } = focusHost("/");
    screen.getByLabelText("Message").focus();
    await user.tab();
    expect(focusInMenu()).toBe(true);
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalled();
    expect(document.activeElement).toBe(screen.getByLabelText("Message"));
  });

  it("Escape with focus in the composer leaves focus there", async () => {
    const user = userEvent.setup();
    focusHost("/");
    screen.getByLabelText("Message").focus();
    await user.keyboard("{Escape}");
    expect(document.activeElement).toBe(screen.getByLabelText("Message"));
  });

  it("Enter on an in-place /toolbar choice does not steal focus back after Tab-out and mousemove", async () => {
    const user = userEvent.setup();
    focusHost("/toolbar ");
    expect(menuTitle()).toBe("/toolbar");

    const outside = document.createElement("button");
    outside.type = "button";
    outside.textContent = "Outside";
    document.body.appendChild(outside);

    const rows = rowEls();
    expect(rows.length).toBe(2);
    const first = rows[0]!;
    const second = rows[1]!;

    second.focus();
    expect(document.activeElement).toBe(second);
    expect(focusInMenu()).toBe(true);

    // Apply in-place choice; pane stays open.
    await user.keyboard("{Enter}");
    expect(menuTitle()).toBe("/toolbar");

    // Tab out of the menu onto an outside control.
    await user.tab();
    expect(focusInMenu()).toBe(false);
    expect(document.activeElement).toBe(outside);

    // Moving the mouse across the other option within 150 ms must not pull focus back.
    fireEvent.mouseMove(first, { clientX: 200, clientY: 220 });
    expect(focusInMenu()).toBe(false);
    expect(document.activeElement).toBe(outside);
  });
});

describe("command menu closes completely and clears slash text (trial)", () => {
  beforeEach(mountHost);
  afterEach(() => {
    document.body.replaceChildren();
  });

  it("Escape at the root closes the menu and clears the slash text", async () => {
    const user = userEvent.setup();
    const { onClose } = trialHost("/");
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).toBeNull();
    expect(draftValue()).toBe("");
  });

  it("Escape from a submenu closes the whole menu, not one level", async () => {
    const user = userEvent.setup();
    const { onClose } = trialHost("/view ");
    expect(menuTitle()).toBe("/view");
    await user.keyboard("{ArrowDown}");
    expect(draftValue()).toMatch(/^\/view /);
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).toBeNull();
    expect(draftValue()).toBe("");
  });

  it("Escape reached through ArrowRight -> submenu closes from that level too", async () => {
    const user = userEvent.setup();
    trialHost("/");
    await user.keyboard("{ArrowDown}{ArrowRight}");
    expect(menuTitle()).not.toBe("Settings");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).toBeNull();
    expect(draftValue()).toBe("");
  });

  it("an outside click closes the menu and clears the slash text", async () => {
    const { onClose } = trialHost("/view ");
    act(() => {
      fireEvent.pointerDown(document.body);
    });
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).toBeNull();
    expect(draftValue()).toBe("");
  });

  it("running a command closes the menu and clears the slash text", async () => {
    const user = userEvent.setup();
    const { onClose } = trialHost("/");
    const row = rowEls().findIndex((el) => /^\/(new|clear)\b/.test(el.textContent ?? ""));
    expect(row).toBeGreaterThanOrEqual(0);
    for (let i = 0; i < row; i++) await user.keyboard("{ArrowDown}");
    await user.keyboard("{Enter}");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(draftValue()).toBe("");
  });

  it("picking a setting value in /toolbar keeps the menu open; Escape clears the slash text", async () => {
    const user = userEvent.setup();
    const setToolbar = vi.fn();
    const { onClose } = trialHost("/", { setToolbar });
    const toolbar = rowEls().findIndex((row) => /\/toolbar/.test(row.textContent ?? ""));
    expect(toolbar).toBeGreaterThanOrEqual(0);
    for (let i = 0; i < toolbar; i++) await user.keyboard("{ArrowDown}");
    await user.keyboard("{Enter}");
    expect(menuTitle()).toBe("/toolbar");
    expect(setToolbar).not.toHaveBeenCalled();
    await user.keyboard("{ArrowDown}{Enter}");
    expect(setToolbar).toHaveBeenCalledWith(false);
    expect(onClose).not.toHaveBeenCalled();
    // The pick writes its value into the draft and the menu stays open on it;
    // Escape then clears the slash text.
    expect(draftValue()).toBe("/toolbar off");
    expect(menuTitle()).toBe("/toolbar");
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(draftValue()).toBe("");
  });
});

describe("drafts typed before opening a button menu are preserved (1e1d614)", () => {
  beforeEach(mountHost);
  afterEach(() => {
    document.body.replaceChildren();
  });

  function buttonMenu(draft: string) {
    const onClose = vi.fn();
    render(<Host trial initialDraft={draft} initialKind="settings" spies={{ onClose }} />);
    return { onClose };
  }

  it("Escape closes a button-opened menu and leaves ordinary text alone", async () => {
    const user = userEvent.setup();
    const { onClose } = buttonMenu("a half written question");
    expect(menuTitle()).toBe("Settings");
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).toBeNull();
    expect(draftValue()).toBe("a half written question");
  });

  it("an outside click leaves ordinary text alone", () => {
    const { onClose } = buttonMenu("keep me");
    act(() => {
      fireEvent.pointerDown(document.body);
    });
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(draftValue()).toBe("keep me");
  });

  it("never overwrites ordinary text while arrowing through a button-opened menu", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(
      <Host trial initialDraft="my draft" initialKind="language" spies={{ onClose }} />,
    );
    expect(menuTitle()).toBe("/language");
    // Arrows inside the pane: the highlighted option is not echoed over the draft.
    await user.keyboard("{ArrowDown}{ArrowDown}");
    expect(draftValue()).toBe("my draft");
    // Left goes up to the root list inside the menu; the draft is untouched.
    await user.keyboard("{ArrowLeft}");
    expect(menuTitle()).toBe("Settings");
    expect(draftValue()).toBe("my draft");
    // Right enters a pane in the menu without writing `/language ` into the composer.
    await user.keyboard("{ArrowDown}{ArrowRight}");
    expect(menuTitle()).not.toBe("Settings");
    expect(draftValue()).toBe("my draft");
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(draftValue()).toBe("my draft");
  });

  it("ArrowLeft at the root of a button-opened menu is a no-op", async () => {
    const user = userEvent.setup();
    const { onClose } = buttonMenu("keep me");
    await user.keyboard("{ArrowLeft}");
    expect(onClose).not.toHaveBeenCalled();
    expect(menuTitle()).toBe("Settings");
    expect(draftValue()).toBe("keep me");
  });
});

describe("command menu on a stock (non-trial) host", () => {
  beforeEach(mountHost);
  afterEach(() => {
    document.body.replaceChildren();
  });

  it("Escape from a pane closes the menu and clears the slash text", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(<Host trial={false} initialDraft="/view " spies={{ onClose }} />);
    expect(menuTitle()).toBe("/view");
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).toBeNull();
    expect(draftValue()).toBe("");
  });

  it("Escape keeps ordinary text when the menu was opened from the toolbar", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(<Host trial={false} initialDraft="hello" initialKind="settings" spies={{ onClose }} />);
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(draftValue()).toBe("hello");
  });

  it("Escape closes from a nested form page (provider key), not one level", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(
      <Host
        trial={false}
        initialDraft="hello"
        initialKind="provider"
        spies={{ onClose, showByok: true }}
      />,
    );
    await user.keyboard("{ArrowDown}{Enter}");
    expect(screen.getByRole("dialog", { name: "/provider" })).toBeTruthy();
    expect(document.querySelector("input[type='password']")).not.toBeNull();
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(draftValue()).toBe("hello");
  });

  it("shows a visible Back button on the non-trial provider-key form that returns to /provider", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(
      <Host
        trial={false}
        initialDraft="/provider "
        initialKind="provider"
        spies={{ onClose, showByok: true }}
      />,
    );
    await user.keyboard("{ArrowDown}{Enter}");
    expect(screen.getByRole("dialog", { name: "/provider" })).toBeTruthy();
    const back = screen.getByRole("button", { name: "Back" });
    expect(back).toBeTruthy();
    await user.click(back);
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByRole("menu", { name: "/provider" })).toBeTruthy();
    expect(screen.getByRole("menuitemradio", { name: /\/openai/ })).toHaveAttribute("data-cursor", "true");
  });

  it("shows a visible Back button on the non-trial mcp-edit form that returns to /mcp", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(
      <Host
        trial={false}
        initialDraft="/mcp "
        initialKind="mcp"
        spies={{ onClose, allowUserMcp: true, allowAddMcp: true }}
      />,
    );
    await user.click(screen.getByRole("menuitem", { name: /\/mcp new/i }));
    expect(screen.getByRole("dialog", { name: "/mcp" })).toBeTruthy();
    const back = screen.getByRole("button", { name: "Back" });
    expect(back).toBeTruthy();
    await user.click(back);
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByRole("menu", { name: "/mcp" })).toBeTruthy();
  });
});
