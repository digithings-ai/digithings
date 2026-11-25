"use client";

/**
 * Session menu docked above the composer (#3736 UI pass). Same chrome as the
 * slash palette: opaque, composer-width, command/label left, value right.
 * Arrow keys move; Enter toggles, opens a nested list, or commits an exclusive
 * pick (then the menu closes). Escape or Left goes back; Enter or Right
 * submits the row. The hovered or arrow-key row shows the same `>` chevron
 * as a user message and shifts its content right to make room for it.
 */

import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";
import { createPortal } from "react-dom";
import { Button, Input, Label } from "@digithings-ai/ui/ui";
import {
  ComposerMenuHeading,
  ComposerMenuRow,
  ComposerMenuShell,
  ComposerMenuSuggestion,
} from "@digithings-ai/ui/chat/composer-menu";
import {
  EXPORT_CHOICES,
  nextPaletteIndex,
  optionDraft,
  paneDraftForId,
  submenuRows,
  VIEW_LABELS,
} from "@digithings-ai/ui/digichat-ui";
import { chatExportStrings } from "@digithings-ai/ui/chat/transcript";
import {
  committedChatPrefs,
  slashRowPreview,
  useEmbedChatPrefs,
  type AgentSurface,
  type EmbedChatPrefsPreview,
} from "@digithings-ai/ui/chat/stock";
import {
  applyWellKnownMcp,
  wellKnownMcpGrouped,
  wellKnownMcpHost,
  wellKnownMcpSuggestions,
} from "@/components/stock/embed-mcp-catalog";
import {
  connectedMcpConfigs,
  connectedToolIsOn,
  connectedTools,
  cycleMcpAuth,
  emptyMcpConfig,
  MCP_AUTH,
  MCP_ID_RE,
  mcpConfigJson,
  mcpStatus,
  mcpStatusLabel,
  parseMcpSeed,
  type SessionMcpConfig,
} from "@/components/stock/embed-mcp-flow";
import { languageEnglishName, languageMenuDescription } from "@/lib/languages";
import {
  applyThemePick,
  allowedThemeSteps,
  buildProductSlashCommands,
  currentThemeState,
  previewThemePick,
  isPrivateMode,
  languageSelectOptions,
  tenantLanguageCodes,
  subscribePrivateMode,
} from "@/lib/product-slash-commands";
import {
  byokRequiresModel,
  validateBYOKKey,
  validateBYOKModel,
  type BYOKProvider,
} from "@/hooks/use-byok-key";
import { byokActivationGate, pingByokKey } from "@/lib/byok-ping";
import { HOUSE_BACKEND_ID } from "@/lib/provider-label";
import {
  CUSTOM_PROVIDER_MODEL,
  PROVIDER_MENU_ORDER,
  defaultProviderPick,
  providerDisplayName,
  providerKeyPlaceholder,
  providerModelChoices,
  sessionPickerModels,
  tryResolveProviderInput,
  wantsProviderKeyPing,
} from "@/components/stock/embed-provider-flow";
import { listenMcpOAuthResult, startMcpOAuth } from "@/components/stock/embed-mcp-oauth";
import { THINKING_MODES, VIEW_MODES } from "@/lib/view-modes";
import { TRACE_DENSITIES, TRACE_DENSITY_LABELS } from "@digithings-ai/ui/chat/trace-spacing";
import { matchThemeStep } from "@digithings-ai/ui/theme";

export type ComposerMenuKind =
  | "settings"
  | "models"
  | "mcp"
  | "tools"
  | "language"
  | "effort"
  | "search-engine"
  | "view"
  | "density"
  | "theme"
  | "thinking"
  | "toolbar"
  | "scrollbar"
  | "provider"
  | "help"
  | "export";

type MenuView =
  | "main"
  | "language"
  | "models"
  | "effort"
  | "search-engine"
  | "view"
  | "density"
  | "theme"
  | "thinking"
  | "toolbar"
  | "scrollbar"
  | "tools"
  | "mcp"
  | "mcp-edit"
  | "provider"
  | "provider-key"
  | "provider-model"
  | "help"
  | "export";

export type MenuRow = {
  id: string;
  label: string;
  value: string;
  /**
   * One short sentence. Drawn only under the highlighted row, so the list
   * itself stays a name and its current value.
   */
  detail?: string;
  /** Accessible name override (defaults to `label`); used to expose full ids. */
  ariaLabel?: string;
  activate: () => void;
  checked?: boolean;
  /** Single-choice list: radio disc, not On/Off. */
  exclusive?: boolean;
  /** Provider label. Not a control, so arrows and Home/End skip it. */
  heading?: boolean;
  /** Composer text while this row is selected (`/language English`). */
  insert?: string;
  /** Option text the pane filter matches (`English`, `default dark`). */
  token?: string;
  aliases?: readonly string[];
  /**
   * /tools tree: a tool row under its service. `mid` draws `├─`, `last` draws
   * `└─`, like a file listing under its folder.
   */
  branch?: "mid" | "last";
  /** Collapsible provider header: whether its children are shown. */
  expanded?: boolean;
  /** Read-only plain row (no button affordance, no chevron). */
  plain?: boolean;
  /** Reveal `detail` only on hover, keyboard focus, or touch tap. */
  hoverDetail?: boolean;
  /**
   * /models path tree: the rails of the enclosing folders (`│  ` or three
   * spaces each), drawn before the branch glyph of a nested row.
   */
  treePrefix?: string;
  /**
   * A purely visual setting this row would set. The page paints it while
   * the row is highlighted (hover or arrows) and puts the chosen look back
   * when the highlight leaves it, the page changes or the menu closes.
   */
  preview?: MenuRowPreview;
  /**
   * Choosing this row commits a setting: any live preview ends first, then
   * the row applies its value and the menu stays open on the same page with
   * the new value checked. Escape, a click outside or the close actions still
   * close it.
   */
  commits?: boolean;
};

export type MenuRowPreview =
  | { kind: "prefs"; patch: EmbedChatPrefsPreview }
  | { kind: "theme"; preference: "light" | "dark"; palette: string };

/**
 * A tool's name as `/tools` shows it: a trailing note in parentheses, such as
 * "(help docs)", is dropped, so the page lists tool names only.
 */
export function bareToolLabel(label: string): string {
  // String scan, not a regex: a backtracking pattern here is a ReDoS (CodeQL js/polynomial-redos).
  const trimmed = label.trim();
  if (!trimmed.endsWith(")")) return trimmed;
  const open = trimmed.lastIndexOf("(");
  if (open < 0 || trimmed.slice(open + 1, -1).includes(")")) return trimmed;
  const bare = trimmed.slice(0, open).trim();
  return bare || trimmed;
}

/** One node of the /models path tree: a folder (an id segment) or a leaf (a model id). */
export type ModelPathNode =
  | { kind: "folder"; name: string; path: string; children: ModelPathNode[] }
  | { kind: "leaf"; name: string; id: string };

/**
 * The /models tree. Each raw model id is split on `/` like a file path:
 * every segment but the last is a folder, the last is the leaf label. Deeper
 * ids nest deeper; an id without a slash is a top-level leaf, with no
 * invented folder. At every level folders come first, then leaves, each
 * sorted alphabetically (like the /tools list: folders, then files).
 */
export function buildModelPathTree(ids: readonly string[]): ModelPathNode[] {
  const root: ModelPathNode[] = [];
  const seen = new Set<string>();
  for (const id of ids) {
    if (!id || seen.has(id)) continue;
    seen.add(id);
    const parts = id.split("/").filter((part) => part.length > 0);
    if (!parts.length) continue;
    let level = root;
    let path = "";
    for (const part of parts.slice(0, -1)) {
      path = path ? `${path}/${part}` : part;
      let folder = level.find(
        (node): node is Extract<ModelPathNode, { kind: "folder" }> =>
          node.kind === "folder" && node.path === path,
      );
      if (!folder) {
        folder = { kind: "folder", name: part, path, children: [] };
        level.push(folder);
      }
      level = folder.children;
    }
    level.push({ kind: "leaf", name: parts[parts.length - 1]!, id });
  }
  const sort = (nodes: ModelPathNode[]): ModelPathNode[] => {
    nodes.sort((a, b) =>
      a.kind !== b.kind ? (a.kind === "folder" ? -1 : 1) : a.name.localeCompare(b.name),
    );
    for (const node of nodes) if (node.kind === "folder") sort(node.children);
    return nodes;
  };
  return sort(root);
}

/** The /tools tree branch glyph for a row under a service. */
export function treeBranchGlyph(branch: MenuRow["branch"]): string {
  if (branch === "last") return "└─";
  if (branch === "mid") return "├─";
  return "";
}

export type ComposerModelPicker = {
  presets: readonly { id: string; label: string; model: string }[];
  groups: readonly {
    /** Backend provider id: the model id prefix before the first "/". */
    provider: string;
    models: readonly { id: string; label: string; premium?: boolean }[];
    /** A hand-written group can still be manual-only. The catalog never sets it. */
    premium?: boolean;
  }[];
  showFullList: boolean;
};

/**
 * The cursor is the row Enter commits, so a page that has a current value
 * opens on it. The index is read from the rows the page renders, so the list
 * a page shows and the list it indexes are the same list by construction and
 * no separate order constant can drift out of step with the rendering.
 *
 * A page without a current value (the root, the on/off toggles, the tool and
 * server lists) has no row to land on and starts at the top.
 */
export function cursorOnCurrentRow(rows: readonly MenuRow[]): number {
  const index = rows.findIndex(
    (row) => row.exclusive === true && row.checked === true && row.heading !== true,
  );
  if (index >= 0) return index;
  const first = rows.findIndex((row) => row.heading !== true);
  return first >= 0 ? first : 0;
}

function selectableIndexes(rows: readonly MenuRow[]): number[] {
  const indexes: number[] = [];
  rows.forEach((row, index) => {
    if (row.heading !== true) indexes.push(index);
  });
  return indexes;
}

function stepSelectable(current: number, delta: number, rows: readonly MenuRow[]): number {
  const selectable = selectableIndexes(rows);
  if (!selectable.length) return 0;
  const pos = selectable.indexOf(current);
  if (pos < 0) {
    // On a heading (or past the end): one step lands on the nearest selectable
    // row in that direction, without applying the delta a second time.
    if (delta > 0) return selectable.find((index) => index > current) ?? selectable[0] ?? 0;
    return [...selectable].reverse().find((index) => index < current) ?? selectable[selectable.length - 1] ?? 0;
  }
  return selectable[nextPaletteIndex(pos, delta, selectable.length)] ?? selectable[0] ?? 0;
}

export const stepSelectableForTests = stepSelectable;

/**
 * The menu is a tree, not a set of modes: every page has exactly one parent.
 * Back is `MENU_PARENT[view]`; only the root closes. Adding a page means adding
 * one entry here, and it inherits Esc / ← behaviour.
 */
const MENU_PARENT: Record<MenuView, MenuView | null> = {
  main: null,
  language: "main",
  models: "main",
  effort: "main",
  "search-engine": "main",
  view: "main",
  density: "main",
  theme: "main",
  thinking: "main",
  toolbar: "main",
  scrollbar: "main",
  tools: "main",
  mcp: "main",
  "mcp-edit": "mcp",
  provider: "main",
  "provider-key": "provider",
  "provider-model": "provider",
  help: "main",
  export: "main",
};

/** Escape from a pane writes the command without the trailing space. */
const PANE_BACK_TOKEN: Partial<Record<MenuView, string>> = {
  language: "/language",
  models: "/models",
  effort: "/effort",
  "search-engine": "/search-engine",
  view: "/view",
  density: "/density",
  theme: "/theme",
  thinking: "/thinking",
  toolbar: "/toolbar",
  scrollbar: "/scrollbar",
  tools: "/tools",
  mcp: "/mcp",
  provider: "/provider",
  help: "/help",
  export: "/export",
};

/** How long compatibility mouse events trail a touch (tap) activation. */
const TOUCH_COMPAT_MS = 800;

/**
 * Records where the pointer is and reports whether it really moved. Entry into
 * a row, a click, a wheel tick and the compatibility mousemove after them all
 * carry the old position, so only a changed position (or a first-ever mousemove
 * with no prior sample) is movement. `null` is the explicit "unknown" state;
 * viewport (0,0) is a real position.
 */
function observePointer(
  pos: { current: { x: number; y: number } | null },
  x: number,
  y: number,
): boolean {
  if (!Number.isFinite(x) || !Number.isFinite(y)) return false;
  const prev = pos.current;
  pos.current = { x, y };
  if (prev && prev.x === x && prev.y === y) return false;
  return true;
}

/** Focus the composer text input that owns this menu, if one can be found. */
function focusComposerInput(menuRoot: HTMLElement | null): void {
  if (!menuRoot) return;
  const scopes = [menuRoot.parentElement, menuRoot.closest("[data-thread-skin]")];
  for (const scope of scopes) {
    if (!scope) continue;
    const input = Array.from(
      scope.querySelectorAll<HTMLElement>('textarea, input:not([type="hidden"]), [contenteditable="true"]'),
    ).find((el) => !menuRoot.contains(el));
    if (input) {
      input.focus({ preventScroll: true });
      return;
    }
  }
}

const EFFORTS = ["low", "medium", "high"] as const;

const SEARCH_ENGINES = [
  "auto",
  "internal",
  "exa",
  "tavily",
  "parallel",
  "firecrawl",
  "tinyfish",
] as const;

const SEARCH_ENGINE_LABELS: Record<string, string> = {
  auto: "Auto · in-house",
  internal: "In-house",
  exa: "Exa",
  tavily: "Tavily",
  parallel: "Parallel",
  firecrawl: "Firecrawl",
  tinyfish: "Tinyfish",
};

const THINKING_LABELS: Record<string, string> = {
  auto: "Auto · follow view",
  collapsed: "Collapsed",
  open: "Open",
};

function slashName(id: string): string {
  return id.startsWith("/") ? id : `/${id}`;
}

/** The backend's own detail (a domain list), or nothing. No prose around it. */
function agentToolLine(tool: AgentSurface["tools"][number]): string {
  return tool.detail ?? "";
}

type AgentFunction = { name: string; description?: string };

function agentFunctionRows(
  header: MenuRow,
  functions: readonly AgentFunction[],
): MenuRow[] {
  return [
    header,
    ...functions.map((fn, index): MenuRow => {
      const description = fn.description?.trim() || undefined;
      return {
        id: `${header.id}::${fn.name}`,
        label: fn.name,
        ...(description ? { detail: description, hoverDetail: true } : { plain: true }),
        branch: index === functions.length - 1 ? "last" : "mid",
        value: "",
        token: fn.name,
        activate: () => {},
      };
    }),
  ];
}

function agentMcpServerRows(
  server: AgentSurface["mcp"][number],
  view: "tools" | "mcp",
): MenuRow[] {
  const functions = server.functions ?? server.tools.map((name) => ({ name }));
  const description = server.description?.trim() || undefined;
  return agentFunctionRows(
    {
      id: `agent-${view}::${server.label}`,
      label: slashName(server.label),
      ...(description ? { detail: description, hoverDetail: true } : { plain: true }),
      value:
        view === "mcp"
          ? server.host ?? ""
          : functions.length
            ? `${functions.length} tool${functions.length === 1 ? "" : "s"}`
            : "",
      token: server.label,
      aliases: [slashName(server.label)],
      activate: () => {},
    },
    functions,
  );
}

/** The agent owns the tools, so the menu only displays their metadata. */
export function agentSurfaceToolRows(surface: AgentSurface): MenuRow[] {
  const rows = surface.tools.map((tool, i): MenuRow => {
    const name = tool.functionName ?? tool.label;
    const description = tool.description?.trim() || undefined;
    return {
      id: `agent-tools::${tool.kind}::${i}`,
      label: slashName(name),
      value: agentToolLine(tool),
      ...(description ? { detail: description, hoverDetail: true } : { plain: true }),
      token: name,
      aliases: [slashName(name)],
      activate: () => {},
    };
  });
  return rows.concat(surface.mcp.flatMap((server) => agentMcpServerRows(server, "tools")));
}

export function agentSurfaceMcpRows(surface: AgentSurface): MenuRow[] {
  return surface.mcp.flatMap((server) => agentMcpServerRows(server, "mcp"));
}

function initialView(kind: ComposerMenuKind): MenuView {
  if (kind === "models") return "models";
  if (kind === "language") return "language";
  if (kind === "effort") return "effort";
  if (kind === "search-engine") return "search-engine";
  if (kind === "view") return "view";
  if (kind === "density") return "density";
  if (kind === "theme") return "theme";
  if (kind === "thinking") return "thinking";
  if (kind === "toolbar") return "toolbar";
  if (kind === "scrollbar") return "scrollbar";
  if (kind === "tools") return "tools";
  if (kind === "mcp") return "mcp";
  if (kind === "provider") return "provider";
  if (kind === "help") return "help";
  if (kind === "export") return "export";
  return "main";
}

/**
 * The composer the panes anchor to: the digichat skin's composer, else the
 * thread composer every other skin marks for the shared palette
 * (`SkinPaletteBridge`, `data-skin-palette-composer`).
 */
function composerHost(): HTMLElement | null {
  if (typeof document === "undefined") return null;
  return (
    document.querySelector<HTMLElement>('[data-thread-skin="digichat"] .aui-composer-root') ??
    document.querySelector<HTMLElement>("[data-skin-palette-composer]")
  );
}

/**
 * Square scroll indicator for the menu body.
 *
 * Safari draws its overlay scrollbar as an OS capsule and ignores
 * `::-webkit-scrollbar` shape rules, so the native bar is hidden and this
 * 6px track/thumb is painted instead. It follows scroll position, keyboard
 * scrolling and list changes, and can be dragged.
 */
function createRequestCounter() {
  let id = 0;
  return {
    next: () => ++id,
    isCurrent: (token: number) => token === id,
    invalidate: () => {
      id += 1;
    },
  };
}

export function EmbedComposerMenu({
  kind,
  models,
  defaultModel,
  picker,
  onClose,
  onActivateProvider,
  onClearProvider,
  onPickSessionModel,
  providerActive,
  initialProvider,
  providerSeed,
  mcpSeed,
}: {
  kind: ComposerMenuKind;
  models?: readonly string[];
  /** Deployment default: `auto` (or empty) makes Auto the checked first row. */
  defaultModel?: string;
  /** Catalog presets and provider groups. Absent keeps the id list. */
  picker?: ComposerModelPicker;
  onClose: () => void;
  onActivateProvider?: (key: string, provider: BYOKProvider, model: string) => void;
  onClearProvider?: () => void;
  onPickSessionModel?: (id: string) => void;
  providerActive?: { provider: BYOKProvider; model: string } | null;
  initialProvider?: BYOKProvider;
  providerSeed?: string;
  mcpSeed?: string;
}) {
  const api = useEmbedChatPrefs();
  /**
   * Close the menu for good, from any page. The composer text that was
   * driving it (`/`, `/language nl`) goes with it so a closed menu never
   * leaves stale command input behind. `paletteFromDraft` is the host's
   * "the composer holds slash text" flag: ordinary text typed before a
   * button opened the menu is not slash text and is never touched.
   */
  const [providerReq] = useState(createRequestCounter);
  const dismiss = useCallback(() => {
    providerReq.invalidate();
    if (api.composerDraftBound && api.paletteFromDraft) api.setComposerDraft?.("");
    onClose();
  }, [api, onClose, providerReq]);
  /**
   * The menu may write command text into the composer (the echo of the
   * highlighted option, the pane command of a row it enters) only while the
   * composer already holds slash text. A host that says it does not
   * (`paletteFromDraft === false`: the menu was opened from a button over an
   * ordinary draft) is navigated in place and its draft is never touched.
   */
  const writesDraft = api.composerDraftBound === true && api.paletteFromDraft !== false;
  const menuBodyRef = useRef<HTMLDivElement | null>(null);
  // The menu opens upward from the composer. A centred (empty-thread)
  // composer leaves less room above it than the list's cap, and the top rows
  // then sat off-screen; cap the list to the room that is really there.
  const menuRootRef = useRef<HTMLDivElement | null>(null);
  const [menuRoom, setMenuRoom] = useState<number | null>(null);
  const measureMenuRoom = useCallback(() => {
    const anchor = menuRootRef.current?.parentElement;
    if (!anchor) return;
    const hint = api.trialCommands ? 60 : 32; // header and keyboard hints
    const room = Math.floor(anchor.getBoundingClientRect().top - 12 - hint);
    setMenuRoom(Math.max(128, room));
  }, [api.trialCommands]);
  // No deps: the menu mounts and unmounts with the trigger, so measure after
  // every commit (a same-value set bails out) and again on resize.
  useLayoutEffect(() => {
    measureMenuRoom();
  });
  useEffect(() => {
    window.addEventListener("resize", measureMenuRoom);
    return () => window.removeEventListener("resize", measureMenuRoom);
  }, [measureMenuRoom]);
  const available = sessionPickerModels(models ?? [], providerActive?.provider ?? null);
  const tenantLanguages = api.languageOptions;
  const allowedLanguages = api.allowedLanguages;
  const languages = useMemo(
    () =>
      languageSelectOptions(
        tenantLanguageCodes({ languageOptions: tenantLanguages, allowedLanguages }),
      ),
    [tenantLanguages, allowedLanguages],
  );
  const toolOnInput = useMemo(
    () => ({
      digisearch: committedChatPrefs(api).digisearch,
      vault: committedChatPrefs(api).vault,
      webSearch: committedChatPrefs(api).webSearch,
      extraToolOn: api.extraToolOn,
    }),
    [api],
  );
  const toolRows = useMemo(
    () =>
      connectedTools({
        hasDigisearch: api.hasDigisearch,
        hasVault: api.hasVault,
        tenantAllowsWeb: api.tenantAllowsWeb,
        catalogTools: api.catalogTools,
        mcpServers: api.mcpServers,
        mcpCustom: committedChatPrefs(api).mcpCustom,
      }),
    [api],
  );
  const committedMcpCustom = committedChatPrefs(api).mcpCustom;
  const mcpConfigs = useMemo(
    () => connectedMcpConfigs(api.mcpServers, committedMcpCustom),
    [api.mcpServers, committedMcpCustom],
  );

  const [view, setView] = useState<MenuView>(() => initialView(kind));
  const [cursor, setCursor] = useState(0);
  const [hoveredDetailId, setHoveredDetailId] = useState<string | null>(null);
  const [focusedDetailId, setFocusedDetailId] = useState<string | null>(null);
  const [touchDetailId, setTouchDetailId] = useState<string | null>(null);
  /** The page the cursor was last seeded for; a page change seeds it again. */
  const [seededView, setSeededView] = useState<MenuView | null>(null);
  const [providerPick, setProviderPick] = useState<BYOKProvider>(
    () =>
      tryResolveProviderInput(providerSeed ?? "") ??
      defaultProviderPick(providerActive?.provider, initialProvider),
  );
  const [keyDraft, setKeyDraft] = useState("");
  const [modelDraft, setModelDraft] = useState("");
  const [customModel, setCustomModel] = useState(false);
  const [providerError, setProviderError] = useState<string | null>(null);
  const [providerPending, setProviderPending] = useState(false);
  const [liveModels, setLiveModels] = useState<{ id: string; label: string }[] | undefined>();
  const [mcpDraft, setMcpDraft] = useState<SessionMcpConfig>(() => emptyMcpConfig());
  const [mcpFieldName, setMcpFieldName] = useState("");
  const [mcpFieldValue, setMcpFieldValue] = useState("");
  const [mcpError, setMcpError] = useState<string | null>(null);
  const [mcpOAuthBusy, setMcpOAuthBusy] = useState(false);
  const [mcpSuggestIndex, setMcpSuggestIndex] = useState(-1);
  const [mcpIdDropdownOpen, setMcpIdDropdownOpen] = useState(false);
  // The suggestion list overlays the menu, so it is portalled out of the menu
  // body's scroll box. This box is the anchor the list follows.
  const [mcpIdAnchor, setMcpIdAnchor] = useState<{
    top: number;
    left: number;
    width: number;
  } | null>(null);
  const mcpIdFieldRef = useRef<HTMLDivElement | null>(null);
  const keyInputRef = useRef<HTMLInputElement>(null);
  const customModelRef = useRef<HTMLInputElement>(null);
  const aliveRef = useRef(true);
  const echoArmed = useRef(false);
  const mcpDraftRef = useRef(mcpDraft);
  const keyFormId = useId();
  const menuDescBase = useId();
  // `/private` lives in a module store, not in prefs, so the row's on/off
  // value has to subscribe or it stays stale after a toggle.
  const privateOn = useSyncExternalStore(subscribePrivateMode, isPrivateMode, () => false);
  // Pointer kind of the latest pointer event ("touch" | "mouse" | "pen" | "").
  // Touch is only trusted for a short window around the activation, so a real
  // mouse on a hybrid device is never stuck in touch mode.
  const pointerKind = useRef("");
  const touchUntil = useRef(0);
  const lastInputModality = useRef<"keyboard" | "pointer">("keyboard");
  // Roving focus: set when a key navigation starts with DOM focus inside the
  // menu so focus follows the cursor row after the render that moves it.
  const pendingRowFocus = useRef(false);
  // Set when the pending request must wait for a pane change: the pane key
  // (`view` + sub-state) active when it was armed. Focus is not handed out
  // until the pane actually changes, so an in-place activation can never be
  // satisfied by a later cursor move on the same pane.
  const pendingFocusFromPane = useRef<string | null>(null);
  const pendingRowFocusTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [rowFocusTick, setRowFocusTick] = useState(0);
  const lastPointerPos = useRef<{ x: number; y: number } | null>(null);
  const openKey = `${kind}\0${providerSeed ?? ""}\0${mcpSeed ?? ""}`;
  const [appliedOpen, setAppliedOpen] = useState("");

  useEffect(() => {
    mcpDraftRef.current = mcpDraft;
  }, [mcpDraft]);

  const invalidateProviderRequests = useCallback(() => {
    providerReq.invalidate();
    setProviderPending(false);
  }, [providerReq]);

  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
      providerReq.invalidate();
    };
  }, [providerReq]);

  useEffect(() => {
    providerReq.invalidate();
  }, [openKey, providerReq]);

  if (appliedOpen !== openKey) {
    setAppliedOpen(openKey);
    const next = initialView(kind);
    const providerSeeded =
      kind === "provider" ? tryResolveProviderInput(providerSeed ?? "") : undefined;
    const mcpOpened = kind === "mcp" ? parseMcpSeed(mcpSeed ?? "") : undefined;
    if (providerSeeded) {
      setView("provider-key");
      setProviderPick(providerSeeded);
    } else if (mcpOpened === "new") {
      setMcpDraft(emptyMcpConfig());
      setView("mcp-edit");
    } else if (typeof mcpOpened === "string") {
      const hit =
        connectedMcpConfigs(api.mcpServers, committedChatPrefs(api).mcpCustom).find((s) => s.id === mcpOpened) ??
        applyWellKnownMcp({ ...emptyMcpConfig(), label: mcpOpened }, mcpOpened);
      setMcpDraft(hit);
      setView("mcp-edit");
    } else {
      setView(next);
      if (kind === "provider") {
        setProviderPick(defaultProviderPick(providerActive?.provider, initialProvider));
      }
    }
    setKeyDraft("");
    setModelDraft("");
    setCustomModel(false);
    setProviderError(null);
    setProviderPending(false);
    setLiveModels(undefined);
    setMcpFieldName("");
    setMcpFieldValue("");
    setMcpError(null);
    setMcpSuggestIndex(-1);
    setMcpIdDropdownOpen(false);
  }

  // Live preview: a highlighted visual row (theme, view, density, scrollbar)
  // paints the page before it is chosen. Nothing is stored. Moving to a
  // non-visual row, leaving the page or closing the menu paints the chosen
  // look again; choosing the row commits it.
  const apiRef = useRef(api);
  useEffect(() => {
    apiRef.current = api;
  }, [api]);
  const prefsPreviewOn = useRef(false);
  const themeBaseRef = useRef<ReturnType<typeof currentThemeState> | null>(null);
  /** The chosen theme while a preview paints another; the checked row reads it. */
  const [themeBase, setThemeBase] = useState<ReturnType<typeof currentThemeState> | null>(null);
  const endPrefsPreview = useCallback(() => {
    if (!prefsPreviewOn.current) return;
    prefsPreviewOn.current = false;
    apiRef.current.previewPrefs?.(null);
  }, []);
  const endThemePreview = useCallback(() => {
    const base = themeBaseRef.current;
    if (!base) return;
    themeBaseRef.current = null;
    setThemeBase(null);
    previewThemePick(apiRef.current, null, base);
  }, []);
  const endPreview = useCallback(() => {
    endPrefsPreview();
    endThemePreview();
  }, [endPrefsPreview, endThemePreview]);
  const startPreview = useCallback(
    (target: MenuRowPreview) => {
      const current = apiRef.current;
      if (target.kind === "prefs") {
        endThemePreview();
        if (!current.previewPrefs) return;
        prefsPreviewOn.current = true;
        current.previewPrefs(target.patch);
        return;
      }
      endPrefsPreview();
      // A host that owns the theme but cannot preview it keeps its theme.
      if (current.setTheme && !current.previewTheme) return;
      if (!themeBaseRef.current) {
        const base = currentThemeState(current);
        themeBaseRef.current = base;
        setThemeBase(base);
      }
      previewThemePick(current, target, themeBaseRef.current);
    },
    [endPrefsPreview, endThemePreview],
  );
  useEffect(() => endPreview, [endPreview]);

  /**
   * The root is the same command list the `/` palette filters — one source of
   * truth, so going back never lands on a second, shorter "main". Rows that
   * name a page open it in place; actions run and close the menu.
   */
  const mainRows = useMemo((): MenuRow[] => {
    const NODE_BY_ID: Partial<Record<string, MenuView>> = {
      models: "models",
      mcp: "mcp",
      tools: "tools",
      language: "language",
      view: "view",
      density: "density",
      theme: "theme",
      thinking: "thinking",
      toolbar: "toolbar",
      scrollbar: "scrollbar",
      effort: "effort",
      "search-engine": "search-engine",
      byok: "provider",
      help: "help",
      export: "export",
    };
    return [
      ...buildProductSlashCommands(api)
        .filter((command) => command.id !== "settings")
        // Private session: the stored thread still holds the real typed text.
        .filter((command) => !(privateOn && command.id === "export"))
        .map((command) => {
          const node = NODE_BY_ID[command.id];
          const checks: Record<string, boolean | undefined> = {
            private: privateOn,
          };
          const checked = api.trialCommands ? checks[command.id] : undefined;
          const draft = node ? paneDraftForId(command.id) : null;
          const look = slashRowPreview(command.id, committedChatPrefs(api));
          return {
            id: command.id,
            label: command.label ?? `/${command.id}`,
            ...(api.trialCommands ? { token: command.label?.replace(/^\//, "") ?? command.id } : {}),
            value: command.value ?? "",
            ...(look ? { preview: { kind: "prefs" as const, patch: look } } : {}),
            ...(command.description ? { detail: command.description } : {}),
            ...(draft ? { insert: draft } : {}),
            ...(checked !== undefined ? { checked, commits: true } : {}),
            activate: node
              ? () => {
                  if (writesDraft && draft) api.setComposerDraft?.(draft);
                  else setView(node);
                }
              : () => {
                  command.execute();
                  if (checked !== undefined) return;
                  dismiss();
                },
          };
        }),
      // A two-state setting, so it is one row that flips rather than a page of
      // options. The label names the state you would switch to, the value
      // names the one you are in.
      {
        id: "scroll",
        label: slashName(committedChatPrefs(api).scroll === "free" ? "scroll follow" : "scroll free"),
        value: committedChatPrefs(api).scroll === "free" ? "free" : "follow",
        detail: "Follow the latest message, or leave the scroll where it is.",
        checked: committedChatPrefs(api).scroll === "follow",
        commits: true,
        activate: () => {
          api.setScroll(committedChatPrefs(api).scroll === "free" ? "follow" : "free");
        },
      },
    ];
  }, [api, dismiss, privateOn, writesDraft]);

  const languageRows = useMemo(
    (): MenuRow[] =>
      languages.map((o) => {
        const selected = committedChatPrefs(api).language === o.value;
        const english = languageEnglishName(o.value);
        const description = languageMenuDescription(o.value, o.native);
        const aliases = [o.value, slashName(o.value), o.label, o.native, english].filter(
          (a, i, arr) => Boolean(a) && arr.indexOf(a) === i,
        );
        return {
          id: o.value,
          label: slashName(o.value),
          value: description,
          checked: selected,
          exclusive: true,
          insert: optionDraft("/language", api.trialCommands ? o.value : o.label),
          token: api.trialCommands ? o.value : o.label,
          aliases,
          commits: true,
          activate: () => {
            api.setLanguage(o.value);
          },
        };
      }),
    [languages, api],
  );

  const modelRows = useMemo((): MenuRow[] => {
    // A connected BYOK provider replaces the house catalog with that
    // provider's own models. The catalog picker is the house list.
    if (picker && !providerActive) {
      const selected = committedChatPrefs(api).model;
      const presetRows: MenuRow[] = picker.presets.map((preset) => {
        const token = `preset:${preset.id}`;
        const checked =
          preset.id === "auto"
            ? !selected || selected === "auto" || selected === token
            : selected === token;
        return {
          id: token,
          label: preset.label,
          value: "",
          checked,
          exclusive: true,
          insert: optionDraft("/models", preset.label),
          token: preset.label,
          aliases: [preset.id],
          commits: true,
          activate: () => {
            const next = preset.id === "auto" ? "" : token;
            api.setModel(next);
            onPickSessionModel?.(next);
          },
        };
      });
      // One flat list of models under the modes: each row reads only the
      // model name (the id after its provider path), sorted by provider then
      // name. The pick, the API id and the accessible name stay the full id,
      // and the filter matches the name or the full id (`gpt` finds
      // `openai/gpt-6-luna`, `openai` finds every OpenAI model).
      const leaves = (nodes: ModelPathNode[]): Extract<ModelPathNode, { kind: "leaf" }>[] =>
        nodes.flatMap((node) => (node.kind === "leaf" ? [node] : leaves(node.children)));
      const flat = picker.showFullList
        ? leaves(
            buildModelPathTree(picker.groups.flatMap((group) => group.models.map((m) => m.id))),
          )
        : [];
      // Two providers can ship the same model name; only then the row keeps
      // the full id so the two stay tellable apart.
      const nameCount = new Map<string, number>();
      for (const leaf of flat) nameCount.set(leaf.name, (nameCount.get(leaf.name) ?? 0) + 1);
      const groupRows: MenuRow[] = flat.map((node) => ({
        id: node.id,
        ariaLabel: node.id,
        label: (nameCount.get(node.name) ?? 0) > 1 ? node.id : node.name,
        value: "",
        checked: selected === node.id,
        exclusive: true,
        insert: optionDraft("/models", node.id),
        token: node.id,
        aliases: node.name !== node.id ? [node.name] : [],
        commits: true,
        activate: () => {
          api.setModel(node.id);
          onPickSessionModel?.(node.id);
        },
      }));
      if (presetRows.length || groupRows.length) return [...presetRows, ...groupRows];
    }
    // Auto is only a real option when the deployment default is Auto (no
    // pinned model); a tenant that pins a default should not offer a way to
    // silently leave it.
    const defaultIsAuto =
      !providerActive &&
      defaultModel !== undefined &&
      (!defaultModel.trim() || defaultModel.trim() === "auto");
    const autoRows: MenuRow[] = defaultIsAuto
      ? [
          {
            id: "auto",
            label: "auto",
            value: "deployment default",
            checked: !committedChatPrefs(api).model || committedChatPrefs(api).model === "auto",
            exclusive: true,
            insert: optionDraft("/models", "auto"),
            token: "auto",
            commits: true,
            activate: () => {
              api.setModel("");
            },
          },
        ]
      : [];
    if (!available.length) {
      if (autoRows.length) return autoRows;
      return [
        {
          id: "none",
          label: "No published models",
          value: "",
          activate: () => {
            setView("main");
          },
        },
      ];
    }
    return [
      ...autoRows,
      ...available.map((id, _i, all) => {
        const name = id.slice(id.lastIndexOf("/") + 1);
        const clash =
          all.filter((other) => other.slice(other.lastIndexOf("/") + 1) === name).length > 1;
        return {
          id,
          ariaLabel: id,
          label: clash ? id : name,
          aliases: name !== id ? [name] : [],
          value: "",
          checked: (providerActive?.model || committedChatPrefs(api).model) === id,
          exclusive: true,
          insert: optionDraft("/models", id),
          token: id,
          commits: true,
          activate: () => {
            api.setModel(id);
            onPickSessionModel?.(id);
          },
        };
      }),
    ];
  }, [available, api, defaultModel, onPickSessionModel, picker, providerActive]);

  const effortRows = useMemo(
    (): MenuRow[] =>
      EFFORTS.map((id) => ({
        id,
        label: slashName(id),
        value: "",
        checked: committedChatPrefs(api).effort === id,
        exclusive: true,
        insert: optionDraft("/effort", id),
        token: id,
        commits: true,
        activate: () => {
          api.setEffort(id);
        },
      })),
    [api],
  );

  const engineRows = useMemo(
    (): MenuRow[] =>
      SEARCH_ENGINES.map((id) => ({
        id,
        label: slashName(id),
        value: SEARCH_ENGINE_LABELS[id] ?? "",
        checked: (committedChatPrefs(api).searchEngine || "auto") === id,
        exclusive: true,
        insert: optionDraft("/search-engine", id),
        token: id,
        commits: true,
        activate: () => {
          api.setSearchEngine(id);
        },
      })),
    [api],
  );

  const viewRows = useMemo(
    (): MenuRow[] =>
      VIEW_MODES.map((id) => ({
        id,
        label: slashName(id),
        value: VIEW_LABELS[id],
        checked: committedChatPrefs(api).view === id,
        exclusive: true,
        insert: optionDraft("/view", id),
        token: id,
        preview: { kind: "prefs", patch: { view: id } },
        commits: true,
        activate: () => {
          api.setView(id);
        },
      })),
    [api],
  );

  // The whole conversation, in either format. The rows run and close the
  // menu; the skin's runner (`bindThreadExport`) does the download.
  const exportStrings = useMemo(
    () => chatExportStrings(api.prefs.language),
    [api.prefs.language],
  );
  const exportRows = useMemo(
    (): MenuRow[] =>
      // Private session: no format rows either, even if `/export ` is typed.
      privateOn
        ? []
        : EXPORT_CHOICES.map((choice) => ({
            id: `export-${choice.value}`,
            label: choice.value === "html" ? exportStrings.html : exportStrings.markdown,
            value: "",
            detail: exportStrings.conversationHint,
            insert: optionDraft("/export", choice.value),
            token: choice.value,
            activate: () => {
              if (!privateOn) api.exportThread?.(choice.value === "html" ? "html" : "md");
              dismiss();
            },
          })),
    [api, dismiss, exportStrings, privateOn],
  );

  const densityRows = useMemo(
    (): MenuRow[] =>
      TRACE_DENSITIES.map((id) => ({
        id,
        label: slashName(id),
        value: TRACE_DENSITY_LABELS[id],
        checked: committedChatPrefs(api).density === id,
        exclusive: true,
        insert: optionDraft("/density", id),
        token: id,
        preview: { kind: "prefs", patch: { density: id } },
        commits: true,
        activate: () => {
          api.setDensity(id);
        },
      })),
    [api],
  );

  const themeRows = useMemo((): MenuRow[] => {
    // While a row is previewed the page paints that row; the checked row is
    // still the chosen theme.
    const state = themeBase ?? currentThemeState(api);
    const current = matchThemeStep(state.preference, state.palette, state.resolved);
    return allowedThemeSteps(api.themes).map((step) => ({
      id: step.id,
      label: slashName(`${step.palette}-${step.mode}`),
      value: step.label,
      checked: current.id === step.id,
      exclusive: true,
      insert: slashName(`theme ${step.palette} ${step.mode}`),
      token: `${step.palette} ${step.mode}`,
      aliases: [`${step.palette}-${step.mode}`, step.mode, step.palette],
      preview: { kind: "theme", preference: step.mode, palette: step.palette },
      commits: true,
      activate: () => {
        if (api.setTheme && current.id === step.id) {
          // On a host that owns the theme (an embed), the checked row drops
          // the visitor's pick, so the chat follows the parent / tenant again.
          applyThemePick(api, "auto", step.palette);
        } else {
          // Document theme (the app): any row, the checked one included,
          // pins that mode and palette, as before 2.6.6.
          applyThemePick(api, step.mode, step.palette);
        }
      },
    }));
  }, [api, themeBase]);

  const thinkingRows = useMemo(
    (): MenuRow[] =>
      THINKING_MODES.map((id) => ({
        id,
        label: slashName(id),
        value: THINKING_LABELS[id] ?? "",
        checked: committedChatPrefs(api).thinking === id,
        exclusive: true,
        insert: optionDraft("/thinking", id),
        token: id,
        commits: true,
        activate: () => {
          api.setThinking(id);
        },
      })),
    [api],
  );

  const toolbarRows = useMemo(
    (): MenuRow[] => [
      {
        id: "on",
        label: slashName("on"),
        value: "Show composer toolbar",
        checked: committedChatPrefs(api).toolbar === true,
        exclusive: true,
        insert: optionDraft("/toolbar", "on"),
        token: "on",
        commits: true,
        activate: () => {
          api.setToolbar(true);
        },
      },
      {
        id: "off",
        label: slashName("off"),
        value: "Hide composer toolbar",
        checked: committedChatPrefs(api).toolbar === false,
        exclusive: true,
        insert: optionDraft("/toolbar", "off"),
        token: "off",
        commits: true,
        activate: () => {
          api.setToolbar(false);
        },
      },
    ],
    [api],
  );

  const scrollbarRows = useMemo(
    (): MenuRow[] => [
      {
        id: "always",
        label: slashName("always"),
        value: "Always visible",
        checked: committedChatPrefs(api).scrollbars === "always",
        exclusive: true,
        insert: optionDraft("/scrollbar", "always"),
        token: "always",
        preview: { kind: "prefs", patch: { scrollbars: "always" } },
        commits: true,
        activate: () => {
          api.setScrollbars("always");
        },
      },
      {
        id: "auto",
        label: slashName("auto"),
        value: "Show while scrolling",
        checked: committedChatPrefs(api).scrollbars === "auto",
        exclusive: true,
        insert: optionDraft("/scrollbar", "auto"),
        token: "auto",
        preview: { kind: "prefs", patch: { scrollbars: "auto" } },
        commits: true,
        activate: () => {
          api.setScrollbars("auto");
        },
      },
    ],
    [api],
  );

  const toggleTool = useCallback(
    (id: string) => {
      if (id === "digisearch") api.setDigisearch(!committedChatPrefs(api).digisearch);
      else if (id === "digivault") api.setVault(!committedChatPrefs(api).vault);
      else if (id === "websearch") api.setWebSearch(!committedChatPrefs(api).webSearch);
      else api.setExtraTool(id, !api.extraToolOn(id));
    },
    [api],
  );

  const commitMcpDraft = useCallback(
    (next: SessionMcpConfig) => {
      const id = next.id.trim().toLowerCase();
      const draft = { ...next, id: next.source === "operator" ? next.id : id };
      setMcpDraft(draft);
      if (!MCP_ID_RE.test(id)) {
        setMcpError(next.id.trim() ? "id must be a lowercase slug (a-z, 0-9, _, -)" : null);
        return;
      }
      setMcpError(null);
      api.setMcpConfig(draft, mcpDraft.source === "session" ? mcpDraft.id : id);
    },
    [api, mcpDraft.id, mcpDraft.source],
  );

  useEffect(() => {
    return listenMcpOAuthResult((msg) => {
      const draft = mcpDraftRef.current;
      if (msg.id && draft.id && msg.id !== draft.id) return;
      setMcpOAuthBusy(false);
      if (msg.error) {
        setMcpError(msg.error);
        return;
      }
      if (msg.accessToken) {
        commitMcpDraft({ ...draft, token: msg.accessToken });
      }
    });
  }, [commitMcpDraft]);

  const authenticateMcp = useCallback(async () => {
    const draft = mcpDraftRef.current;
    if (!MCP_ID_RE.test(draft.id)) {
      setMcpError("id must be a lowercase slug (a-z, 0-9, _, -)");
      return;
    }
    if (draft.source === "session" && !draft.url.trim()) {
      setMcpError("Add a URL before Authenticate.");
      return;
    }
    setMcpOAuthBusy(true);
    setMcpError(null);
    try {
      await startMcpOAuth({
        id: draft.id,
        url: draft.source === "session" ? draft.url : undefined,
        clientId: draft.extra.client_id,
        scopes: draft.extra.scopes,
      });
    } catch (e) {
      setMcpOAuthBusy(false);
      setMcpError(e instanceof Error ? e.message : "Could not start OAuth.");
    }
  }, []);

  const toolsRows = useMemo((): MenuRow[] => {
    // An agent chat has one name source: the backend rows. No rows means an
    // empty panel. The install config list, including its `/` prefix, is a
    // second name source and is not used here.
    if (api.agentSurface || api.toolControl === "agent") {
      return api.agentSurface ? agentSurfaceToolRows(api.agentSurface) : [];
    }
    if (!toolRows.length) {
      return [
        {
          id: "tools-none",
          label: "No tools",
          value: "This install",
          activate: () => {
            if (kind === "tools") dismiss();
            else {
              setView("main");
            }
          },
        },
      ];
    }
    // Past the early return above an agent chat has already gone to its own
    // rows, so only `locked` can make this panel read-only.
    const readOnly = api.toolControl === "locked";
    // A file-system-like tree: the service as `/slash`, its tools under it.
    return toolRows.flatMap((t): MenuRow[] => {
      const on = connectedToolIsOn(t.id, toolOnInput);
      const state = on ? "On" : "Off";
      const group: MenuRow = {
        id: t.id,
        label: slashName(t.slash),
        value: state,
        checked: on,
        insert: optionDraft("/tools", t.slash),
        token: t.slash,
        activate: () => {
          if (readOnly) return;
          toggleTool(t.id);
        },
      };
      const configured = t.tools ?? [];
      const count = configured.length || (t.builtinTools?.length ?? 0);
      // A tool closes its branch when it is the last one, or the last one in
      // its sub-header group.
      const branchAt = (i: number): MenuRow["branch"] =>
        i === count - 1 || (configured[i]?.group ?? "") !== (configured[i + 1]?.group ?? "")
          ? "last"
          : "mid";
      const subs = configured.flatMap((sub, i): MenuRow[] => {
        const subOn = on && api.extraToolOn(sub.id);
        const subLabel = sub.id;
        const groupName = sub.group?.trim() ?? "";
        const opensGroup = groupName !== "" && groupName !== (configured[i - 1]?.group?.trim() ?? "");
        const heading: MenuRow[] = opensGroup
          ? [
              {
                id: `${t.id}::group::${groupName}`,
                label: groupName,
                value: "",
                heading: true,
                activate: () => {},
              },
            ]
          : [];
        return [
          ...heading,
          {
            id: `${t.id}::${sub.id}`,
            label: subLabel,
            branch: branchAt(i),
            value: subOn ? "On" : "Off",
            checked: subOn,
            insert: optionDraft("/tools", subLabel),
            token: subLabel,
            activate: () => {
              if (readOnly || !on) return;
              api.setExtraTool(sub.id, !api.extraToolOn(sub.id));
            },
          },
        ];
      });
      // Built-in tools follow the service switch, so they carry its state but
      // no switch of their own.
      const builtins = configured.length
        ? []
        : (t.builtinTools ?? []).map(
            (sub, i): MenuRow => ({
              id: `${t.id}::${sub.id}`,
              label: sub.id,
              branch: branchAt(i),
              value: state,
              token: sub.id,
              activate: () => {},
            }),
          );
      return [group, ...subs, ...builtins];
    });
  }, [api, dismiss, kind, toggleTool, toolOnInput, toolRows]);

  const mcpRows = useMemo((): MenuRow[] => {
    const readOnly = api.toolControl === "agent" || api.toolControl === "locked";
    const agent = api.toolControl === "agent";
    if (api.agentSurface) {
      const surfaceRows = agentSurfaceMcpRows(api.agentSurface);
      return surfaceRows.length
        ? surfaceRows
        : [{ id: "mcp-none", label: "No MCP servers", value: "This agent", activate: () => {} }];
    }
    if (agent && mcpConfigs.length === 0) {
      return toolRows.map((t) => ({
        id: t.id,
        label: t.id,
        value: "On",
        insert: optionDraft("/mcp", t.id),
        token: t.id,
        activate: () => {},
      }));
    }
    const rows: MenuRow[] = mcpConfigs.map((s) => {
      const status = mcpStatus(s, api.extraToolOn(s.id));
      const label = s.id;
      return {
        id: s.id,
        label,
        value: agent ? "On" : mcpStatusLabel(status),
        insert: optionDraft("/mcp", label),
        token: label,
        activate: () => {
          if (readOnly) return;
          setMcpDraft(s);
          setMcpError(null);
          setMcpSuggestIndex(-1);
          setMcpIdDropdownOpen(false);
          setView("mcp-edit");
        },
      };
    });
    if (api.allowAddMcp && !readOnly) {
      rows.push({
        id: "mcp-new",
        label: slashName("mcp new"),
        value: "Add",
        activate: () => {
          setMcpDraft(emptyMcpConfig());
          setMcpError(null);
          setMcpSuggestIndex(-1);
          setMcpIdDropdownOpen(false);
          setView("mcp-edit");
        },
      });
    }
    return rows;
  }, [api, mcpConfigs, toolRows]);

  const mcpSuggestions = useMemo(
    () => (mcpDraft.source === "session" ? wellKnownMcpSuggestions(mcpDraft.id) : []),
    [mcpDraft.id, mcpDraft.source],
  );
  const mcpSuggestionGroups = useMemo(() => wellKnownMcpGrouped(mcpSuggestions), [mcpSuggestions]);
  const mcpIdListOpen =
    mcpIdDropdownOpen && mcpDraft.source === "session" && mcpSuggestions.length > 0;

  const applyMcpSuggestion = useCallback(
    (id: string) => {
      commitMcpDraft(applyWellKnownMcp(mcpDraft, id));
      setMcpSuggestIndex(-1);
      setMcpIdDropdownOpen(false);
    },
    [commitMcpDraft, mcpDraft],
  );

  const closeMcpIdDropdown = useCallback(() => {
    setMcpIdDropdownOpen(false);
    setMcpSuggestIndex(-1);
  }, []);

  const activateProvider = useCallback(
    async (model: string) => {
      if (!onActivateProvider) {
        setProviderError("This surface does not accept a provider key.");
        return;
      }
      const format = validateBYOKKey(keyDraft, providerPick);
      if (format) {
        setProviderError(format);
        setView("provider-key");
        return;
      }
      const modelErr = validateBYOKModel(model, providerPick);
      if (modelErr) {
        setProviderError(modelErr);
        setView("provider-model");
        return;
      }
      const requestId = providerReq.next();
      setProviderPending(true);
      setProviderError(null);
      const result = await pingByokKey(keyDraft, providerPick, model);
      if (!aliveRef.current || !providerReq.isCurrent(requestId)) return;
      setProviderPending(false);
      const refuse = byokActivationGate(result);
      if (refuse) {
        setProviderError(refuse);
        return;
      }
      onActivateProvider(keyDraft.trim(), providerPick, model.trim());
      dismiss();
    },
    [dismiss, keyDraft, onActivateProvider, providerPick, providerReq],
  );

  const submitProviderKey = useCallback(() => {
    const err = validateBYOKKey(keyDraft, providerPick);
    if (err) {
      setProviderError(err);
      return;
    }
    setProviderError(null);
    if (!byokRequiresModel(providerPick)) {
      void activateProvider("");
      return;
    }
    setView("provider-model");
    setCustomModel(false);
    if (wantsProviderKeyPing(providerPick)) {
      const requestId = providerReq.next();
      setProviderPending(true);
      void pingByokKey(keyDraft, providerPick, "", { requireModel: false }).then((result) => {
        if (!aliveRef.current || !providerReq.isCurrent(requestId)) return;
        setProviderPending(false);
        if (result.ok && result.models?.length) setLiveModels(result.models);
      });
    }
  }, [activateProvider, keyDraft, providerPick, providerReq]);

  const providerRows = useMemo((): MenuRow[] => {
    // The house backend is a provider choice too: selecting it drops any BYOK
    // key and returns routing to Cheaper Inference.
    const rows: MenuRow[] = [
      {
        id: HOUSE_BACKEND_ID,
        label: slashName(HOUSE_BACKEND_ID),
        value: "Default · no key",
        checked: !providerActive,
        exclusive: true,
        activate: () => {
          invalidateProviderRequests();
          onClearProvider?.();
          dismiss();
        },
      },
      ...PROVIDER_MENU_ORDER.map((id) => ({
        id,
        label: slashName(id),
        value: `${providerDisplayName(id)} · own key`,
        checked: providerActive?.provider === id,
        exclusive: true,
        activate: () => {
          invalidateProviderRequests();
          setProviderPick(id);
          setKeyDraft("");
          setModelDraft("");
          setCustomModel(false);
          setProviderError(null);
          setLiveModels(undefined);
          setView("provider-key");
        },
      })),
    ];
    return rows;
  }, [dismiss, invalidateProviderRequests, onClearProvider, providerActive]);

  const providerModelRows = useMemo((): MenuRow[] => {
    return providerModelChoices(providerPick, liveModels).map((m) => ({
      id: m.id || "default",
      label: m.label,
      value: m.id && m.id !== CUSTOM_PROVIDER_MODEL ? m.id : "",
      activate: () => {
        if (m.id === CUSTOM_PROVIDER_MODEL) {
          setCustomModel(true);
          setModelDraft("");
          return;
        }
        void activateProvider(m.id);
      },
    }));
  }, [activateProvider, liveModels, providerPick]);

  const rows =
    view === "main"
      ? mainRows
      : view === "language"
        ? languageRows
        : view === "effort"
          ? effortRows
          : view === "view"
            ? viewRows
            : view === "density"
              ? densityRows
              : view === "thinking"
              ? thinkingRows
              : view === "toolbar"
                ? toolbarRows
                : view === "scrollbar"
                  ? scrollbarRows
                  : view === "theme"
                ? themeRows
                : view === "tools"
                    ? toolsRows
                    : view === "mcp"
                      ? mcpRows
                      : view === "mcp-edit"
                        ? []
                        : view === "provider"
                          ? providerRows
                          : view === "provider-model"
                            ? providerModelRows
                            : view === "provider-key"
                              ? []
                              : view === "search-engine"
                                ? engineRows
                                : view === "help"
                                  ? []
                                  : view === "export"
                                    ? exportRows
                                    : modelRows;
  const paletteFilter =
    (view === "main" && !api.trialCommands) ||
    view === "help" ||
    view === "mcp-edit" ||
    view === "provider-key" ||
    (view === "provider-model" && customModel)
      ? ""
      : (api.paletteQuery ?? "");
  const selection = submenuRows(
    rows.map((row) => ({ ...row, token: row.token ?? row.label })),
    paletteFilter,
    // Model lists match anywhere in the name or full id (`flash`, `luna`,
    // `openai`), start-of-name matches first.
    { contains: view === "models" || view === "provider-model" },
  );
  const shown = selection.rows;
  const title =
    view === "language"
      ? "/language"
      : view === "models"
        ? "/models"
        : view === "effort"
          ? "/effort"
          : view === "view"
            ? "/view"
            : view === "density"
              ? "/density"
              : view === "theme"
              ? "/theme"
                : view === "thinking"
                  ? "/thinking"
                  : view === "toolbar"
                    ? "/toolbar"
                    : view === "scrollbar"
                      ? "/scrollbar"
                      : view === "tools"
                        ? "/tools"
                  : view === "mcp" || view === "mcp-edit"
                    ? "/mcp"
                    : view === "provider" || view === "provider-key" || view === "provider-model"
                      ? "/provider"
                      : view === "search-engine"
                        ? "/search-engine"
                        : view === "help"
                          ? "/help"
                          : view === "export"
                            ? "/export"
                            : "Settings";

  const safeCursor = shown.length ? Math.min(cursor, shown.length - 1) : 0;
  if (safeCursor !== cursor) setCursor(safeCursor);

  const previewTarget = shown[safeCursor]?.preview;
  const previewKey = previewTarget ? JSON.stringify(previewTarget) : "";
  useEffect(() => {
    if (!previewKey) endPreview();
    else startPreview(JSON.parse(previewKey) as MenuRowPreview);
  }, [endPreview, previewKey, startPreview]);

  /**
   * The cursor belongs to the page, not to the moment the menu opened: a
   * page with a current value opens on it, so Enter commits what is set
   * instead of the first row. The seed is read from the rows the page
   * renders, so the list a page shows and the list it indexes are the same
   * list by construction.
   */
  if (seededView !== view) {
    const from = seededView;
    setSeededView(view);
    let seed = cursorOnCurrentRow(shown);
    // A filter already typed when the page opens (pasted or typed before the
    // menu mounted) positions the cursor the same way a later keystroke does.
    if (selection.ambiguous) seed = -1;
    else if (selection.cursor >= 0) seed = selection.cursor;
    if (view === "provider" && (from === "provider-key" || from === "provider-model")) {
      // Back from a provider form: land on the provider the user opened, not
      // on the one that happens to be connected (index 0 is HOUSE_BACKEND_ID).
      const picked = PROVIDER_MENU_ORDER.indexOf(providerPick);
      if (picked >= 0) seed = picked + 1;
    }
    setCursor(seed);
    setHoveredDetailId(null);
    setFocusedDetailId(null);
    setTouchDetailId(null);
  }
  const filterKey = `${view}\0${paletteFilter}`;
  const [appliedFilter, setAppliedFilter] = useState(filterKey);
  if (appliedFilter !== filterKey) {
    setAppliedFilter(filterKey);
    // An ambiguous alias highlights nothing: Enter waits for a deliberate choice.
    if (selection.ambiguous) setCursor(-1);
    else if (selection.cursor >= 0) setCursor(selection.cursor);
  }

  // Form pages own the arrow keys and read-only pages have no rows; neither
  // can advertise "↑↓ navigate". Only the back gesture is true there.
  const formPage =
    view === "provider-key" || (view === "provider-model" && customModel) || view === "mcp-edit";
  const canNavigate = shown.length > 0 && !formPage && view !== "help";

  const runRow = useCallback(
    (row: MenuRow | undefined) => {
      if (!row) return;
      if (row.insert && writesDraft) api.setComposerDraft?.(row.insert);
      if (row.commits) endPreview();
      row.activate();
    },
    [api, endPreview, writesDraft],
  );

  useEffect(() => {
    if (!echoArmed.current) return;
    echoArmed.current = false;
    // The echo shows the highlighted OPTION in the composer (`/view quiet`).
    // On the root list a row's insert is its pane command (`/language `), and
    // writing that is how a pane opens: arrowing past it would enter its
    // submenu instead of moving the cursor. Only Right/Enter open a pane.
    if (view === "main" || !writesDraft) return;
    const row = shown[cursor];
    if (row?.insert) api.setComposerDraft?.(row.insert);
  }, [api, cursor, shown, view, writesDraft]);

  useEffect(() => {
    const observe = (x: number, y: number) => observePointer(lastPointerPos, x, y);
    const touchWindow = () => {
      pointerKind.current = "touch";
      touchUntil.current = Date.now() + TOUCH_COMPAT_MS;
    };
    const onPointerMove = (event: PointerEvent) => {
      if (event.pointerType === "touch") touchWindow();
      else if (event.pointerType) {
        pointerKind.current = event.pointerType;
        touchUntil.current = 0;
      }
      // Position is recorded by mousemove only: pointermove fires first, and
      // recording here would make the row's mousemove look like a repeat.
    };
    const onMouseMove = (event: MouseEvent) => {
      observe(event.clientX, event.clientY);
    };
    const onPointerDownWindow = (event: PointerEvent | MouseEvent) => {
      lastInputModality.current = "pointer";
      if ("pointerType" in event && event.pointerType) {
        if (event.pointerType === "touch") touchWindow();
        else {
          pointerKind.current = event.pointerType;
          touchUntil.current = 0;
        }
      }
      // Activation (click) may reflow the list under a stationary pointer; the
      // entry that follows is not user movement.
      observe(event.clientX, event.clientY);
    };
    const onPointerUpWindow = (event: PointerEvent) => {
      if (event.pointerType === "touch") touchWindow();
    };
    const onWheel = (event: WheelEvent) => {
      observe(event.clientX, event.clientY);
    };
    const onKeyDownModality = () => {
      lastInputModality.current = "keyboard";
    };
    window.addEventListener("mousemove", onMouseMove, { passive: true });
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    window.addEventListener("pointerdown", onPointerDownWindow, { capture: true, passive: true });
    window.addEventListener("mousedown", onPointerDownWindow, { capture: true, passive: true });
    window.addEventListener("pointerup", onPointerUpWindow, { capture: true, passive: true });
    window.addEventListener("wheel", onWheel, { capture: true, passive: true });
    window.addEventListener("keydown", onKeyDownModality, { capture: true, passive: true });
    return () => {
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerdown", onPointerDownWindow, true);
      window.removeEventListener("mousedown", onPointerDownWindow, true);
      window.removeEventListener("pointerup", onPointerUpWindow, true);
      window.removeEventListener("wheel", onWheel, true);
      window.removeEventListener("keydown", onKeyDownModality, true);
    };
  }, []);

  const move = useCallback(
    (delta: number) => {
      if (!shown.length) return;
      echoArmed.current = true;
      setCursor((c) => stepSelectable(c, delta, shown));
    },
    [shown],
  );

  /**
   * One level up (Left, the Back control). The root has nothing above it, so
   * there it does nothing and never closes the menu; Escape is the only way
   * out (`dismiss`).
   */
  const goBack = useCallback(() => {
    // Leaving a provider form (or custom-model sub-state) abandons any in-flight
    // key check or model lookup so its completion cannot activate or mutate state.
    if (view === "provider-key" || view === "provider-model") {
      invalidateProviderRequests();
    }
    // A custom-model draft is a sub-state of provider-model, not a page.
    if (view === "provider-model" && customModel) {
      setCustomModel(false);
      return;
    }
    const parent = MENU_PARENT[view];
    if (!parent) return;
    const back = PANE_BACK_TOKEN[view];
    if (parent === "main" && writesDraft && back) {
      api.setComposerDraft?.(api.trialCommands ? "/" : back);
      return;
    }
    if (view === "mcp-edit") {
      setMcpIdDropdownOpen(false);
      setMcpSuggestIndex(-1);
      setMcpError(null);
    }
    // The page we land on seeds its own cursor (the current value, or the
    // provider row the user drilled into).
    setView(parent);
  }, [api, customModel, invalidateProviderRequests, view, writesDraft]);

  useEffect(() => {
    if (!api.trialCommands) return;
    const dismissOutsideComposer = (event: PointerEvent) => {
      const host = menuRootRef.current?.parentElement;
      if (!host || !(event.target instanceof Node) || host.contains(event.target)) return;
      dismiss();
    };
    document.addEventListener("pointerdown", dismissOutsideComposer);
    return () => document.removeEventListener("pointerdown", dismissOutsideComposer);
  }, [api, dismiss]);

  useEffect(() => {
    if (view === "provider-key") keyInputRef.current?.focus();
    if (view === "provider-model" && customModel) customModelRef.current?.focus();
  }, [view, customModel]);

  const paneKey = `${view}:${customModel ? "custom" : ""}`;

  const clearPendingRowFocus = useCallback(() => {
    if (pendingRowFocusTimer.current) {
      clearTimeout(pendingRowFocusTimer.current);
      pendingRowFocusTimer.current = null;
    }
    pendingRowFocus.current = false;
    pendingFocusFromPane.current = null;
  }, []);

  useEffect(() => {
    const onFocusIn = (event: FocusEvent) => {
      if (!pendingRowFocus.current) return;
      const target = event.target;
      if (target instanceof Node && !menuRootRef.current?.contains(target)) {
        clearPendingRowFocus();
      }
    };
    document.addEventListener("focusin", onFocusIn, true);
    return () => {
      document.removeEventListener("focusin", onFocusIn, true);
      clearPendingRowFocus();
    };
  }, [clearPendingRowFocus]);

  /**
   * Ask the next render to put DOM focus on the cursor row. `leavesPane` is for
   * actions that replace the pane (Enter/Right on a branch row, Back, Left):
   * the pane changes a render later (the draft round-trips through the host),
   * so focus must wait for the NEW pane instead of landing on a row of the pane
   * being torn down and then falling to <body> with it.
   */
  const armRowFocus = useCallback(
    (leavesPane = false) => {
      const active = typeof document !== "undefined" ? document.activeElement : null;
      const inMenu = !!active && !!menuRootRef.current?.contains(active);
      clearPendingRowFocus();
      if (!inMenu) return;
      pendingRowFocus.current = true;
      pendingFocusFromPane.current = leavesPane ? paneKey : null;
      setRowFocusTick((t) => t + 1);
      // Never let an unconsumed request steal focus from a later, unrelated render.
      pendingRowFocusTimer.current = setTimeout(() => {
        pendingRowFocus.current = false;
        pendingFocusFromPane.current = null;
        pendingRowFocusTimer.current = null;
      }, 150);
    },
    [clearPendingRowFocus, paneKey],
  );

  // The Back button unmounts with the pane it leaves; keep roving focus alive.
  const goBackKeepingFocus = useCallback(() => {
    armRowFocus(true);
    goBack();
  }, [armRowFocus, goBack]);

  const onKeyDown = useCallback(
    (event: KeyboardEvent) => {
      if (event.key === "Tab") {
        clearPendingRowFocus();
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        clearPendingRowFocus();
        if (view === "mcp-edit" && mcpIdDropdownOpen) {
          closeMcpIdDropdown();
        }
        // Closing unmounts the focused row. When focus was inside the menu
        // hand it back to the composer instead of letting it fall to <body>.
        const active = document.activeElement;
        const focusWasInMenu = !!active && !!menuRootRef.current?.contains(active);
        dismiss();
        if (focusWasInMenu) focusComposerInput(menuRootRef.current);
        return;
      }
      // mcp-edit owns its keys (id-list arrows/Enter, auth radios). Do not steal them.
      if (formPage || (api.trialCommands && view === "help")) return;
      if (event.key === "ArrowDown") {
        event.preventDefault();
        event.stopPropagation();
        armRowFocus();
        move(1);
        return;
      }
      if (event.key === "ArrowUp") {
        event.preventDefault();
        event.stopPropagation();
        armRowFocus();
        move(-1);
        return;
      }
      // Left/right are actions, not scrolling: right submits like Enter and
      // left goes back like Escape. The hint row spells this out.
      if (event.key === "ArrowRight") {
        event.preventDefault();
        event.stopPropagation();
        armRowFocus(true);
        runRow(shown[cursor]);
        return;
      }
      if (event.key === "ArrowLeft") {
        event.preventDefault();
        event.stopPropagation();
        armRowFocus(true);
        goBack();
        return;
      }
      if (event.key === "Home") {
        event.preventDefault();
        event.stopPropagation();
        echoArmed.current = true;
        armRowFocus();
        setCursor(selectableIndexes(shown)[0] ?? 0);
        return;
      }
      if (event.key === "End") {
        event.preventDefault();
        event.stopPropagation();
        echoArmed.current = true;
        armRowFocus();
        const selectable = selectableIndexes(shown);
        setCursor(selectable[selectable.length - 1] ?? Math.max(0, shown.length - 1));
        return;
      }
      if (event.key === "Enter") {
        if (event.target instanceof HTMLElement && event.target.closest("[data-composer-menu-back]")) return;
        event.preventDefault();
        event.stopPropagation();
        // Like ArrowRight: a branch row replaces the pane, so focus must follow.
        armRowFocus(true);
        runRow(shown[cursor]);
      }
    },
    [api.trialCommands, armRowFocus, clearPendingRowFocus, closeMcpIdDropdown, cursor, dismiss, formPage, goBack, mcpIdDropdownOpen, move, runRow, shown, view],
  );

  useEffect(() => {
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [onKeyDown]);

  // Roving focus: after a key navigation that began inside the menu, move DOM
  // focus (outline, accessible description) onto the new cursor row.
  useEffect(() => {
    if (!pendingRowFocus.current) return;
    const fromPane = pendingFocusFromPane.current;
    if (fromPane !== null && fromPane === paneKey) return;
    const row = menuBodyRef.current?.querySelector<HTMLElement>('[data-cursor="true"]');
    if (!row) return;
    clearPendingRowFocus();
    if (document.activeElement !== row) row.focus({ preventScroll: true });
  }, [clearPendingRowFocus, rowFocusTick, cursor, paneKey, shown]);

  // Keep the arrow-key cursor inside the scroll viewport. Without this the
  // cursor walks past the fold on long pages (language, models) and the menu
  // looks frozen because the row it moved to is out of sight.
  useEffect(() => {
    const body = menuBodyRef.current;
    if (!body) return;
    const row = body.querySelector<HTMLElement>('[data-cursor="true"]');
    if (!row) return;
    const rowRect = row.getBoundingClientRect();
    const bodyRect = body.getBoundingClientRect();
    if (rowRect.top < bodyRect.top) {
      body.scrollTop -= bodyRect.top - rowRect.top;
    } else if (rowRect.bottom > bodyRect.bottom) {
      body.scrollTop += rowRect.bottom - bodyRect.bottom;
    }
  }, [cursor, view]);

  // The suggestion list is absolutely positioned against its own anchor, so
  // it has to follow the id field: the field scrolls inside the menu body
  // and the page scrolls under the menu.
  const placeMcpIdDropdown = useCallback(() => {
    const field = mcpIdFieldRef.current;
    if (!field) return;
    const rect = field.getBoundingClientRect();
    setMcpIdAnchor((prev) => {
      const top = Math.round(rect.bottom);
      const left = Math.round(rect.left);
      const width = Math.round(rect.width);
      if (prev && prev.top === top && prev.left === left && prev.width === width) return prev;
      return { top, left, width };
    });
  }, []);

  useEffect(() => {
    if (!mcpIdListOpen) return;
    placeMcpIdDropdown();
    window.addEventListener("scroll", placeMcpIdDropdown, true);
    window.addEventListener("resize", placeMcpIdDropdown);
    return () => {
      window.removeEventListener("scroll", placeMcpIdDropdown, true);
      window.removeEventListener("resize", placeMcpIdDropdown);
    };
  }, [mcpIdListOpen, placeMcpIdDropdown]);

  const onRowKey = (event: ReactKeyboardEvent, index: number) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      runRow(shown[index]);
    }
  };

  const formView =
    view === "provider-key" || (view === "provider-model" && customModel) || view === "mcp-edit";

  // The suggestion list lives in a zero-height anchor that follows the id
  // field, so it overlays the menu instead of being clipped by the menu
  // body's scroll box. The anchor is a direct child of the document body, so
  // no ancestor of the menu can clip the list.
  const mcpIdSuggestions =
    mcpIdListOpen && mcpIdAnchor && typeof document !== "undefined"
      ? createPortal(
          <div
            data-mcp-id-anchor
            className="fixed z-[60]"
            style={{
              top: mcpIdAnchor.top,
              left: mcpIdAnchor.left,
              width: mcpIdAnchor.width,
              height: 0,
            }}
          >
            <div
              id="mcp-id-suggestions"
              role="listbox"
              aria-labelledby="mcp-id-label"
              data-mcp-id-dropdown
              className="border-hair bg-surface absolute inset-x-0 top-full z-20 mt-px max-h-40 overflow-y-auto overscroll-contain rounded-none border"
              onMouseDown={(e) => e.preventDefault()}
            >
              {mcpSuggestionGroups.map((g) => (
                <div key={g.group}>
                  <div className="text-ink-mute px-3 py-1 text-xs">{g.group}</div>
                  {g.servers.map((row) => {
                    const index = mcpSuggestions.findIndex((s) => s.id === row.id);
                    const highlighted = index === mcpSuggestIndex;
                    return (
                      <ComposerMenuSuggestion
                        key={row.id}
                        id={`mcp-suggest-${row.id}`}
                        type="button"
                        role="option"
                        tabIndex={-1}
                        aria-label={row.id}
                        aria-selected={highlighted}
                        data-cursor={highlighted ? "true" : undefined}
                        highlighted={highlighted}
                        ref={(node) => {
                          if (!highlighted || !node) return;
                          const root = node.closest("[data-mcp-id-dropdown]");
                          if (!(root instanceof HTMLElement)) return;
                          const n = node.getBoundingClientRect();
                          const r = root.getBoundingClientRect();
                          if (n.bottom > r.bottom) root.scrollTop += n.bottom - r.bottom;
                          else if (n.top < r.top) root.scrollTop -= r.top - n.top;
                        }}
                        onMouseEnter={() => setMcpSuggestIndex(index)}
                        onClick={() => applyMcpSuggestion(row.id)}
                      >
                        <span className="min-w-0 flex-1 font-medium break-words [overflow-wrap:anywhere]">
                          {row.id}
                        </span>
                        <span className="text-ink-mute min-w-0 truncate text-right text-xs">
                          {wellKnownMcpHost(row.url) || row.auth}
                        </span>
                      </ComposerMenuSuggestion>
                    );
                  })}
                </div>
              ))}
            </div>
          </div>,
          document.body,
        )
      : null;

  const body = (
    <ComposerMenuShell
      rootRef={menuRootRef}
      bodyRef={menuBodyRef}
      room={menuRoom}
      title={title}
      form={formView || (api.trialCommands === true && view === "help")}
      canNavigate={canNavigate}
      explicitHeader={api.trialCommands || formView}
      onBack={view !== "main" ? goBackKeepingFocus : undefined}
    >
          {view === "provider-key" ? (
            <Label className="flex flex-col items-stretch gap-1 px-3 py-1.5" htmlFor={keyFormId}>
              <span className="text-ink-mute text-xs">Paste API key, then Enter</span>
              <Input
                ref={keyInputRef}
                id={keyFormId}
                type="password"
                value={keyDraft}
                placeholder={providerKeyPlaceholder(providerPick)}
                autoComplete="off"
                spellCheck={false}
                aria-invalid={Boolean(providerError)}
                className="border-hair bg-transparent w-full rounded-none border px-2 py-1.5 font-mono text-sm outline-none h-auto"
                onChange={(e) => {
                  setKeyDraft(e.target.value);
                  setProviderError(null);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    submitProviderKey();
                  }
                }}
              />
            </Label>
          ) : null}
          {view === "provider-model" && customModel ? (
            <Label className="flex flex-col items-stretch gap-1 px-3 py-1.5">
              <span className="text-ink-mute text-xs">Model slug, then Enter</span>
              <Input
                ref={customModelRef}
                type="text"
                value={modelDraft}
                autoComplete="off"
                spellCheck={false}
                className="border-hair bg-transparent w-full rounded-none border px-2 py-1.5 font-mono text-sm outline-none h-auto"
                onChange={(e) => {
                  setModelDraft(e.target.value);
                  setProviderError(null);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    void activateProvider(modelDraft);
                  }
                }}
              />
            </Label>
          ) : null}
          {view === "mcp-edit" ? (
            <div className="flex flex-col gap-2 px-3 py-1.5">
              <pre className="border-hair text-ink-mute max-h-32 overflow-auto border px-2 py-1.5 font-mono text-[11px] leading-4">
                {mcpConfigJson(mcpDraft)}
              </pre>
              <div className="flex flex-col items-stretch gap-1">
                <span className="text-ink-mute text-xs" id="mcp-id-label">
                  id
                </span>
                <div className="relative z-10" data-mcp-id-field ref={mcpIdFieldRef}>
                  <Input
                    type="text"
                    value={mcpDraft.id}
                    disabled={mcpDraft.source === "operator"}
                    placeholder="linear"
                    autoComplete="off"
                    spellCheck={false}
                    role="combobox"
                    aria-labelledby="mcp-id-label"
                    aria-autocomplete="list"
                    aria-expanded={mcpIdListOpen}
                    aria-controls={mcpDraft.source === "session" ? "mcp-id-suggestions" : undefined}
                    aria-activedescendant={
                      mcpIdListOpen && mcpSuggestIndex >= 0 && mcpSuggestions[mcpSuggestIndex]
                        ? `mcp-suggest-${mcpSuggestions[mcpSuggestIndex]!.id}`
                        : undefined
                    }
                    className="border-hair bg-transparent w-full rounded-none border px-2 py-1 font-mono text-sm outline-none disabled:opacity-60 h-auto"
                    onFocus={() => {
                      if (mcpDraft.source !== "session") return;
                      placeMcpIdDropdown();
                      setMcpIdDropdownOpen(true);
                    }}
                    onBlur={(e) => {
                      const root = e.currentTarget.closest("[data-mcp-id-field]");
                      if (e.relatedTarget instanceof Node && root?.contains(e.relatedTarget))
                        return;
                      closeMcpIdDropdown();
                    }}
                    onChange={(e) => {
                      setMcpSuggestIndex(-1);
                      if (mcpDraft.source === "session") {
                        placeMcpIdDropdown();
                        setMcpIdDropdownOpen(true);
                      }
                      commitMcpDraft(applyWellKnownMcp(mcpDraft, e.target.value));
                    }}
                    onKeyDown={(e) => {
                      if (mcpDraft.source === "operator") return;
                      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                        if (!mcpSuggestions.length) return;
                        e.preventDefault();
                        e.stopPropagation();
                        if (!mcpIdDropdownOpen) {
                          placeMcpIdDropdown();
                          setMcpIdDropdownOpen(true);
                          setMcpSuggestIndex(e.key === "ArrowDown" ? 0 : mcpSuggestions.length - 1);
                          return;
                        }
                        const delta = e.key === "ArrowDown" ? 1 : -1;
                        setMcpSuggestIndex((i) => {
                          if (i < 0) return delta === 1 ? 0 : mcpSuggestions.length - 1;
                          return nextPaletteIndex(i, delta, mcpSuggestions.length);
                        });
                        return;
                      }
                      if (e.key === "Enter") {
                        if (!mcpIdListOpen) return;
                        const hit =
                          mcpSuggestIndex >= 0 ? mcpSuggestions[mcpSuggestIndex] : undefined;
                        if (!hit) return;
                        e.preventDefault();
                        e.stopPropagation();
                        applyMcpSuggestion(hit.id);
                      }
                    }}
                  />
                  {mcpIdSuggestions}
                </div>
              </div>
              <Label className="flex flex-col items-stretch gap-1">
                <span className="text-ink-mute text-xs">label</span>
                <Input
                  type="text"
                  value={mcpDraft.label}
                  autoComplete="off"
                  spellCheck={false}
                  className="border-hair bg-transparent w-full rounded-none border px-2 py-1 font-mono text-sm outline-none h-auto"
                  onChange={(e) => commitMcpDraft({ ...mcpDraft, label: e.target.value })}
                />
              </Label>
              {mcpDraft.source === "session" ? (
                <Label className="flex flex-col items-stretch gap-1">
                  <span className="text-ink-mute text-xs">url</span>
                  <Input
                    type="url"
                    value={mcpDraft.url}
                    placeholder="https://…"
                    autoComplete="off"
                    spellCheck={false}
                    className="border-hair bg-transparent w-full rounded-none border px-2 py-1 font-mono text-sm outline-none h-auto"
                    onChange={(e) => commitMcpDraft({ ...mcpDraft, url: e.target.value })}
                  />
                </Label>
              ) : (
                <p className="text-ink-mute text-xs">url is operator-managed (BFF)</p>
              )}
              <div className="flex flex-col items-stretch gap-1">
                <span className="text-ink-mute text-xs" id="mcp-auth-label">
                  auth
                </span>
                <div
                  role="radiogroup"
                  aria-labelledby="mcp-auth-label"
                  className="border-hair flex border"
                  onKeyDown={(e) => {
                    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
                    e.preventDefault();
                    e.stopPropagation();
                    const delta = e.key === "ArrowRight" ? 1 : -1;
                    const next = cycleMcpAuth(mcpDraft.auth, delta);
                    commitMcpDraft({ ...mcpDraft, auth: next });
                    queueMicrotask(() => {
                      document.getElementById(`mcp-auth-${next}`)?.focus();
                    });
                  }}
                >
                  {MCP_AUTH.map((kind, index) => {
                    const selected = mcpDraft.auth === kind;
                    return (
                      <button
                        key={kind}
                        id={`mcp-auth-${kind}`}
                        type="button"
                        role="radio"
                        aria-checked={selected}
                        tabIndex={selected ? 0 : -1}
                        className={`min-w-0 flex-1 px-2 py-1 font-mono text-xs outline-none outline-offset-[-1px] ${
                          index > 0 ? "border-hair border-l" : ""
                        } ${selected ? "bg-surface-2 text-ink" : "text-ink-mute hover:bg-surface-2/50 hover:text-ink"}`}
                        onClick={() => commitMcpDraft({ ...mcpDraft, auth: kind })}
                      >
                        {kind}
                      </button>
                    );
                  })}
                </div>
              </div>
              {mcpDraft.auth === "oauth" ? (
                <div className="flex flex-col items-stretch gap-1">
                  <span className="text-ink-mute text-xs">token / oauth client secret</span>
                  <div className="flex min-w-0 items-center gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="h-auto shrink-0 whitespace-nowrap border-hair px-2 py-1"
                      disabled={mcpOAuthBusy}
                      onClick={() => void authenticateMcp()}
                    >
                      {mcpOAuthBusy ? "Authenticating…" : "Authenticate"}
                    </Button>
                    <span className="text-ink-mute whitespace-nowrap text-xs">or</span>
                    <Input
                      type="password"
                      value={mcpDraft.token}
                      placeholder="OAuth token"
                      autoComplete="off"
                      spellCheck={false}
                      className="border-hair bg-transparent min-w-0 flex-1 rounded-none border px-2 py-1 font-mono text-sm outline-none h-auto"
                      onChange={(e) => commitMcpDraft({ ...mcpDraft, token: e.target.value })}
                    />
                  </div>
                </div>
              ) : mcpDraft.auth !== "none" ? (
                <Label className="flex flex-col items-stretch gap-1">
                  <span className="text-ink-mute text-xs">token</span>
                  <Input
                    type="password"
                    value={mcpDraft.token}
                    placeholder="Bearer token"
                    autoComplete="off"
                    spellCheck={false}
                    className="border-hair bg-transparent w-full rounded-none border px-2 py-1 font-mono text-sm outline-none h-auto"
                    onChange={(e) => commitMcpDraft({ ...mcpDraft, token: e.target.value })}
                  />
                </Label>
              ) : null}
              <div className="flex flex-col items-stretch gap-1">
                <span className="text-ink-mute text-xs">other</span>
                {Object.entries(mcpDraft.extra).map(([key, value]) => (
                  <Label key={key} className="flex flex-col items-stretch gap-1">
                    <span className="text-ink-mute text-xs">{key}</span>
                    <Input
                      type="text"
                      value={value}
                      autoComplete="off"
                      spellCheck={false}
                      className="border-hair bg-transparent w-full rounded-none border px-2 py-1 font-mono text-sm outline-none h-auto"
                      onChange={(e) =>
                        commitMcpDraft({
                          ...mcpDraft,
                          extra: { ...mcpDraft.extra, [key]: e.target.value },
                        })
                      }
                    />
                  </Label>
                ))}
                <div className="flex gap-2">
                  <Input
                    type="text"
                    value={mcpFieldName}
                    placeholder="field"
                    autoComplete="off"
                    spellCheck={false}
                    className="border-hair bg-transparent min-w-0 flex-1 rounded-none border px-2 py-1 font-mono text-sm outline-none h-auto"
                    onChange={(e) => setMcpFieldName(e.target.value)}
                  />
                  <Input
                    type="text"
                    value={mcpFieldValue}
                    placeholder="value"
                    autoComplete="off"
                    spellCheck={false}
                    className="border-hair bg-transparent min-w-0 flex-1 rounded-none border px-2 py-1 font-mono text-sm outline-none h-auto"
                    onChange={(e) => setMcpFieldValue(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key !== "Enter") return;
                      e.preventDefault();
                      const key = mcpFieldName.trim();
                      if (
                        !key ||
                        key === "id" ||
                        key === "label" ||
                        key === "url" ||
                        key === "auth" ||
                        key === "token"
                      ) {
                        return;
                      }
                      commitMcpDraft({
                        ...mcpDraft,
                        extra: { ...mcpDraft.extra, [key]: mcpFieldValue },
                      });
                      setMcpFieldName("");
                      setMcpFieldValue("");
                    }}
                  />
                </div>
              </div>
              {mcpError ? (
                <p className="text-danger text-xs" role="alert">
                  {mcpError}
                </p>
              ) : null}
            </div>
          ) : null}
          {view === "help" ? (
            <div className="flex flex-col gap-2 px-3 py-2 text-xs leading-relaxed" data-embed-help>
              {!api.contactEmail ? (
                <>
                  <p className="text-ink-mute">
                    Ask about tenantb policies, procedures and help articles, search internal notes, or
                    check live support tickets.
                  </p>
                  <div className="flex flex-col gap-1">
                    <span className="text-ink-mute text-[11px] uppercase tracking-wide">Try asking</span>
                    <span>How do I raise a support ticket?</span>
                    <span>What is our data retention policy?</span>
                    <span>Summarise my open support tickets.</span>
                  </div>
                </>
              ) : null}
              <div className="flex flex-col gap-1">
                <span className="text-ink-mute text-[11px] uppercase tracking-wide">
                  Commands
                </span>
                <span className="font-mono">
                  {api.contactEmail
                    ? mainRows.map((row) => row.label).join(" · ")
                    : "/models · /language · /tools · /mcp · /settings · /theme · /new"}
                </span>
              </div>
              <span className="text-ink-mute">Enter sends · Shift+Enter adds a line</span>
              <span>
                Need a person?{" "}
                <a className="underline underline-offset-2" href={`mailto:${api.contactEmail ?? "contact@digithings.ai"}`}>
                  {api.contactEmail ?? "contact@digithings.ai"}
                </a>
              </span>
            </div>
          ) : null}
          {view !== "provider-key" &&
          !(view === "provider-model" && customModel) &&
          view !== "mcp-edit" &&
          view !== "help"
            ? shown.map((row, index) => {
                if (row.heading) {
                  return <ComposerMenuHeading key={row.id} label={row.label} value={row.value} />;
                }
                // Touch-only hardware (no hover-capable pointer at all) behaves as
                // touch for every event. On a hybrid, the pointer that produced
                // the current event decides: a mouse is a mouse, and touch is
                // trusted only for the short window around the tap.
                const isTouchOnly = () =>
                  typeof window !== "undefined" &&
                  typeof window.matchMedia === "function" &&
                  (window.matchMedia("(hover: none)").matches ||
                    window.matchMedia("(pointer: coarse)").matches) &&
                  !window.matchMedia("(any-hover: hover)").matches;
                const touchActive = () =>
                  pointerKind.current === "touch" && Date.now() < touchUntil.current;
                const isTouchSequence = () => touchActive() || isTouchOnly();
                return (
                  <ComposerMenuRow
                    key={row.id}
                    id={`dc-menu-${row.id}`}
                    label={row.label}
                    value={row.value}
                    detail={row.detail}
                    detailId={`${menuDescBase}-desc-${index}`}
                    detailVisible={
                      row.hoverDetail
                        ? hoveredDetailId === row.id ||
                          focusedDetailId === row.id ||
                          touchDetailId === row.id
                        : undefined
                    }
                    plain={row.plain}
                    tabIndex={row.hoverDetail ? 0 : undefined}
                    selected={index === cursor}
                    checked={row.checked}
                    checkbox={typeof row.checked === "boolean" && (view === "main" || view === "tools")}
                    exclusive={row.exclusive}
                    expanded={row.expanded}
                    showToggleMark={api.trialCommands}
                    monospace={api.trialCommands || view === "tools" || view === "models"}
                    branch={row.branch ? (row.treePrefix ?? "") + treeBranchGlyph(row.branch) : undefined}
                    aria-label={row.ariaLabel}
                    aria-selected={api.trialCommands ? undefined : index === cursor}
                    onMouseEnter={() => {
                      // Entry is hover disclosure only. The cursor is taken by real
                      // movement (onMouseMove): a row sliding under a stationary
                      // pointer (reflow, wheel scroll) fires entry too. Entry does
                      // not record the position either: a real move reports the
                      // same coordinates on entry and on the mousemove after it.
                      if (row.hoverDetail && !isTouchSequence()) setHoveredDetailId(row.id);
                    }}
                    onMouseMove={(event) => {
                      if (!observePointer(lastPointerPos, event.clientX, event.clientY)) return;
                      if (touchActive()) return;
                      if (!api.trialCommands && index !== cursor) echoArmed.current = true;
                      setCursor(index);
                      if (row.hoverDetail && !isTouchSequence()) setHoveredDetailId(row.id);
                    }}
                    onMouseLeave={() => {
                      if (row.hoverDetail) {
                        setHoveredDetailId((cur) => (cur === row.id ? null : cur));
                      }
                    }}
                    onFocus={(event) => {
                      setCursor(index);
                      if (row.hoverDetail && lastInputModality.current === "keyboard") {
                        setFocusedDetailId(row.id);
                        event.currentTarget.scrollIntoView?.({ block: "nearest" });
                      }
                    }}
                    onBlur={() => {
                      if (row.hoverDetail) {
                        setFocusedDetailId((cur) => (cur === row.id ? null : cur));
                      }
                    }}
                    onPointerDown={() => {
                      lastInputModality.current = "pointer";
                      if (row.hoverDetail) {
                        setFocusedDetailId(null);
                        if (isTouchSequence()) {
                          setHoveredDetailId(null);
                        }
                      }
                    }}
                    onClick={() => {
                      if (row.hoverDetail) {
                        if (isTouchSequence()) {
                          setTouchDetailId((cur) => (cur === row.id ? null : row.id));
                        }
                        return;
                      }
                      // The first tap selects a row and exposes its details.
                      if (touchActive() && index !== cursor &&
                        !(api.trialCommands && row.expanded !== undefined)) {
                        echoArmed.current = true;
                        setCursor(index);
                        return;
                      }
                      runRow(row);
                    }}
                    onKeyDown={(e) => onRowKey(e, index)}
                  />
                );
              })
            : null}
          {providerPending ? (
            <p className="text-ink-mute px-3 py-1 text-xs">Checking key…</p>
          ) : null}
          {providerError ? (
            <p className="text-danger px-3 py-1 text-xs" role="alert">
              {providerError}
            </p>
          ) : null}
    </ComposerMenuShell>
  );

  const host = composerHost();
  if (!host) return null;
  return createPortal(body, host);
}
