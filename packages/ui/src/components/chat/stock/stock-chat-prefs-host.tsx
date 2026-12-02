"use client";

/**
 * Session prefs for full-app stock chrome (#3736). Same session toggles as
 * the embed — no sign-in required. MCP URLs never live here.
 *
 * WS4 Step 3: the hook takes a narrow structural config plus injectable deps
 * instead of the product `DigichatClientConfig`, so the module moves into the
 * package without importing app code. Behavior is unchanged — hosts pass the
 * same app functions and values.
 */

import { useCallback, useMemo, useRef, useState, type ReactNode } from "react";
import {
  DEFAULT_EMBED_CHAT_PREFS,
  EmbedChatPrefsProvider,
  catalogToolsFromClient,
  createDefaultEmbedChatPrefs,
  chromePrefsFromDeploy,
  resetChromePrefsFromDeploy,
  persistDensity,
  persistScroll,
  useStoredDensityAfterMount,
  useStoredScrollAfterMount,
  disabledCatalogIds,
  extraOffFromCatalog,
  type AgentSurface,
  type CatalogToolRow,
  type EmbedChatPrefs,
  type EmbedChatPrefsApi,
} from "./embed-chat-prefs";
// Package twins of the app types (identical literals/shapes; see skin-types.ts).
// Aliased to the app names so the hook body below reads unchanged (WS4).
import {
  isStockComposerMenuKind,
  type StockComposerMenuKind as ComposerMenuKind,
} from "./skin-types";
import type { SkinMcpServerConfig as SessionMcpConfig } from "./skin-types";
import type { ThinkingMode, ViewMode } from "./skin-types";

/** Narrow structural config: only the fields the prefs hook reads. */
import { useThreadCompaction } from "./thread-compaction";

export type StockChatPrefsConfig = {
  catalog: CatalogToolRow[];
  servers: CatalogToolRow[];
  defaultLanguage?: string;
  defaultModel?: string;
  availableModels: readonly string[];
  /** Catalog presets and groups. The menu falls back to raw ids when absent. */
  modelPicker?: {
    presets: readonly { id: string; label: string; model: string }[];
    groups: readonly { provider: string; models: readonly { id: string; label: string }[] }[];
    showFullList: boolean;
  };
  /** Host pre-computes models.allowPicker || features.modelPicker. */
  allowModelPicker?: boolean;
  view: ViewMode;
  thinking: ThinkingMode;
  /** Deployment default. A stored `dt-density` still wins for this user. */
  density?: "compact" | "default" | "airy";
  effort?: "low" | "medium" | "high";
  searchEngine?: string;
  toolbar?: boolean;
  scrollbars?: "always" | "auto";
  /** Deployment default for follow/free. A stored `dt-scroll` still wins. */
  scroll?: { mode: "follow" | "free" };
  tenantAllowsWeb: boolean;
  showByok: boolean;
  contactEmail?: string;
  themes?: readonly string[];
  /** The stateless trial command surface. */
  trialCommands?: boolean;
  localCompaction?: boolean;
  /**
   * The backend that serves this chat, as a display label. The host owns
   * the provider vocabulary; absent means unknown.
   */
  providerLabel?: string;
  /** The agent slot label for a hosted agent. Absent means no slot. */
  agentLabel?: string;
  /** The agent's live tools and MCP servers (see `EmbedChatPrefsApi`). */
  agentSurface?: AgentSurface;
  /** Render gate for the context meter. */
  showContextMeter?: boolean;
  /** Model id the context meter sizes to when the session names none. */
  meterModel?: string;
  allowUserServers?: boolean;
  allowAddForm?: boolean;
  /** Foundry is `agent`, a host lock is `locked`, otherwise tools toggle. */
  toolControl?: "toggle" | "locked" | "agent";
};

/** Injectable product deps: pure app functions the package must not import. */
export type StockChatPrefsDeps = {
  defaultLanguageCode: string;
  detectLanguage?: () => string | undefined;
  resolveLanguage?: (code: string) => string | null | undefined;
  resolveWebSearch?: (tenantAllows: boolean, userPref: boolean) => boolean;
  mcpOps: {
    replace: (
      list: readonly SessionMcpConfig[],
      previousId: string,
      next: SessionMcpConfig,
    ) => SessionMcpConfig[];
    connected: (
      operator: readonly CatalogToolRow[],
      custom: readonly SessionMcpConfig[],
    ) => SessionMcpConfig[];
    headerValue: (
      configs: readonly SessionMcpConfig[],
      extraToolOn: (id: string) => boolean,
      allowSessionUrls: boolean,
    ) => string | undefined;
  };
  renderMenuPanes?: (args: {
    kind: ComposerMenuKind;
    models: readonly string[];
    defaultModel?: string;
    modelPicker?: StockChatPrefsConfig["modelPicker"];
    providerSeed?: string;
    mcpSeed?: string;
    onClose: () => void;
  }) => ReactNode;
  onOpenSessions?: () => void;
  onOpenArtifacts?: () => void;
};

const defaultResolveWebSearch = (tenantAllows: boolean, userPref: boolean) =>
  tenantAllows && userPref;

const defaultOpenSessions = () => {
  document.querySelector("[data-memory-thread-list]")?.scrollIntoView({
    block: "nearest",
  });
};

export function useStockChatPrefs({
  config,
  deps,
  sessionKey,
  hasSessions,
  hasArtifacts = false,
  newThread,
  redo,
}: {
  config: StockChatPrefsConfig;
  deps: StockChatPrefsDeps;
  sessionKey: string;
  hasSessions: boolean;
  /** Gating flag for /artifacts. Off until an artifact surface is wired. */
  hasArtifacts?: boolean;
  newThread: () => void;
  redo: () => void;
}) {
  const catalogTools = useMemo(
    () =>
      catalogToolsFromClient({
        tools: { catalog: config.catalog },
        mcp: { servers: config.servers },
      }),
    [config.catalog, config.servers],
  );
  const [chatPrefs, setChatPrefs] = useState<EmbedChatPrefs>(() => ({
    ...DEFAULT_EMBED_CHAT_PREFS,
    language: (config.defaultLanguage || deps.detectLanguage?.()) ?? deps.defaultLanguageCode,
    model: initialStockSessionModel(config),
    extra: extraOffFromCatalog(catalogTools),
    view: config.view,
    thinking: config.thinking,
    // No storage on the first render: the server cannot read dt-density, so
    // the stored choice is applied after mount (useStoredDensityAfterMount).
    ...chromePrefsFromDeploy(
      {
        density: config.density,
        effort: config.effort,
        searchEngine: config.searchEngine,
        toolbar: config.toolbar,
        scrollbars: config.scrollbars,
        scroll: config.scroll?.mode,
      },
      null,
    ),
  }));
  useStoredDensityAfterMount(setChatPrefs);
  useStoredScrollAfterMount(setChatPrefs);
  const [composerMenu, setComposerMenu] = useState<null | ComposerMenuKind>(null);
  const [paletteQuery, setPaletteQuery] = useState("");
  const [paletteFromDraft, setPaletteFromDraft] = useState(false);
  const draftSink = useRef<(text: string) => void>(() => {});
  const [composerDraftBound, setComposerDraftBound] = useState(false);
  const syncPalette = useCallback(
    (next: {
      kind: "closed" | "commands" | "pane";
      menu: "close" | "keep" | string;
      filter: string;
    }) => {
      setPaletteQuery(next.filter);
      setPaletteFromDraft(next.kind !== "closed");
      if (next.menu === "close") setComposerMenu(null);
      else if (next.menu !== "keep" && isStockComposerMenuKind(next.menu)) {
        setComposerMenu(next.menu);
      }
    },
    [],
  );
  const bindComposerDraft = useCallback((setText: (text: string) => void) => {
    draftSink.current = setText;
    setComposerDraftBound(true);
  }, []);
  const setComposerDraft = useCallback((text: string) => {
    draftSink.current(text);
  }, []);
  const exportSink = useRef<((format: "md" | "html") => void) | null>(null);
  const [threadExportBound, setThreadExportBound] = useState(false);
  const bindThreadExport = useCallback((run: (format: "md" | "html") => void) => {
    exportSink.current = run;
    setThreadExportBound(true);
  }, []);
  const exportThread = useCallback((format: "md" | "html") => {
    exportSink.current?.(format);
  }, []);
  const compaction = useThreadCompaction(config.localCompaction);
  const compactSink = useRef<(() => void) | null>(null);
  const bindLocalCompaction = useCallback((run: () => void) => {
    compactSink.current = run;
    return () => {
      if (compactSink.current === run) compactSink.current = null;
    };
  }, []);
  const [providerSeed, setProviderSeed] = useState<string | undefined>();
  const [mcpSeed, setMcpSeed] = useState<string | undefined>();
  const chatPrefsRef = useRef(chatPrefs);
  // eslint-disable-next-line react-hooks/refs -- send-time useLatest (#1339)
  chatPrefsRef.current = chatPrefs;

  const catalog = config.catalog;
  const tenantAllowsWeb = config.tenantAllowsWeb;
  const showByok = config.showByok;
  const showModels = config.allowModelPicker === true && config.availableModels.length > 0;

  const getLanguage = useCallback(() => chatPrefsRef.current.language, []);
  const getModel = useCallback(() => {
    const id = chatPrefsRef.current.model.trim();
    return id || undefined;
  }, []);
  const getDisabledTools = useCallback(
    () => disabledCatalogIds(chatPrefsRef.current).join(","),
    [],
  );
  const getEffort = useCallback(() => chatPrefsRef.current.effort, []);
  const getSearchEngine = useCallback(() => chatPrefsRef.current.searchEngine, []);
  const getMcpSession = useCallback(
    () =>
      deps.mcpOps.headerValue(
        deps.mcpOps.connected(config.servers, chatPrefsRef.current.mcpCustom),
        (id) => chatPrefsRef.current.extra[id] !== false,
        config.allowUserServers === true,
      ),
    [config.servers, config.allowUserServers, deps.mcpOps],
  );
  const resolveWebSearch = deps.resolveWebSearch ?? defaultResolveWebSearch;
  const getEnableWebSearch = useCallback(
    () => resolveWebSearch(tenantAllowsWeb, chatPrefsRef.current.webSearch),
    [tenantAllowsWeb, resolveWebSearch],
  );

  const prefsApi = useMemo<EmbedChatPrefsApi>(
    () => ({
      prefs: chatPrefs,
      setWebSearch: (value) => setChatPrefs((p) => ({ ...p, webSearch: value })),
      setDigisearch: (value) => setChatPrefs((p) => ({ ...p, digisearch: value })),
      setVault: (value) => setChatPrefs((p) => ({ ...p, vault: value })),
      setExtraTool: (id, value) =>
        setChatPrefs((p) => ({ ...p, extra: { ...p.extra, [id]: value } })),
      extraToolOn: (id) => chatPrefs.extra[id] !== false,
      setMcpConfig: (config, previousId) =>
        setChatPrefs((p) => ({
          ...p,
          mcpCustom: deps.mcpOps.replace(p.mcpCustom, previousId ?? config.id, config),
        })),
      removeMcpConfig: (id) =>
        setChatPrefs((p) => ({
          ...p,
          mcpCustom: p.mcpCustom.filter((s) => s.id !== id),
        })),
      setLanguage: (code) => {
        const resolved = (deps.resolveLanguage ?? ((c) => c))(code) ?? deps.defaultLanguageCode;
        setChatPrefs((p) => ({ ...p, language: resolved }));
      },
      setView: (mode) => setChatPrefs((p) => ({ ...p, view: mode })),
      setThinking: (value) => setChatPrefs((p) => ({ ...p, thinking: value })),
      setModel: (id) => setChatPrefs((p) => ({ ...p, model: id })),
      availableModels: config.availableModels,
      setEffort: (effort) => setChatPrefs((p) => ({ ...p, effort })),
      setSearchEngine: (engine) => setChatPrefs((p) => ({ ...p, searchEngine: engine })),
      setToolbar: (visible) => setChatPrefs((p) => ({ ...p, toolbar: visible })),
      setScrollbars: (mode) => setChatPrefs((p) => ({ ...p, scrollbars: mode })),
      setDensity: (density) => {
        persistDensity(density);
        setChatPrefs((p) => ({ ...p, density }));
      },
      setScroll: (mode) => {
        persistScroll(mode);
        setChatPrefs((p) => ({ ...p, scroll: mode }));
      },
      reset: () =>
        setChatPrefs({
          ...createDefaultEmbedChatPrefs({ language: deps.defaultLanguageCode }),
          extra: extraOffFromCatalog(catalogTools),
          view: config.view,
          thinking: config.thinking,
          ...resetChromePrefsFromDeploy({
            density: config.density,
            effort: config.effort,
            searchEngine: config.searchEngine,
            toolbar: config.toolbar,
            scrollbars: config.scrollbars,
            scroll: config.scroll?.mode,
          }),
        }),
      tenantAllowsWeb,
      showByok,
      providerLabel: config.providerLabel,
      ...(config.agentLabel !== undefined ? { agentLabel: config.agentLabel } : {}),
      ...(config.agentSurface ? { agentSurface: config.agentSurface } : {}),
      ...(config.showContextMeter !== undefined
        ? { showContextMeter: config.showContextMeter }
        : {}),
      ...(config.meterModel ? { meterModel: config.meterModel } : {}),
      showModels,
      hasDigisearch: catalog.some((e) => e.id === "digisearch"),
      hasVault: catalog.some((e) => e.id === "digivault"),
      hasSessions,
      hasArtifacts,
      allowUserMcp: config.allowUserServers === true,
      allowAddMcp: config.allowAddForm === true,
      catalogTools,
      mcpServers: config.servers,
      sessionKey,
      openSettings: () => {
        setComposerMenu("settings");
      },
      openHelp: () => {
        setComposerMenu("help");
      },
      openTools: () => {
        setComposerMenu("tools");
      },
      openMcp: (seed?: string) => {
        setMcpSeed(seed);
        setComposerMenu("mcp");
      },
      openByok: (seed?: string) => {
        setProviderSeed(seed);
        setComposerMenu("provider");
      },
      openModels: () => {
        setComposerMenu("models");
      },
      openEffort: () => {
        setComposerMenu("effort");
      },
      openSearchEngine: () => {
        setComposerMenu("search-engine");
      },
      openView: () => {
        setComposerMenu("view");
      },
      openDensity: () => {
        setComposerMenu("density");
      },
      openTheme: () => {
        setComposerMenu("theme");
      },
      openThinking: () => {
        setComposerMenu("thinking");
      },
      openLanguage: () => {
        setComposerMenu("language");
      },
      openSessions: deps.onOpenSessions ?? defaultOpenSessions,
      openArtifacts: deps.onOpenArtifacts ?? (() => {}),
      newThread: () => {
        setChatPrefs({
          ...createDefaultEmbedChatPrefs({ language: deps.defaultLanguageCode }),
          extra: extraOffFromCatalog(catalogTools),
          view: config.view,
          thinking: config.thinking,
          ...resetChromePrefsFromDeploy({
            density: config.density,
            effort: config.effort,
            searchEngine: config.searchEngine,
            toolbar: config.toolbar,
            scrollbars: config.scrollbars,
            scroll: config.scroll?.mode,
          }),
        });
        newThread();
      },
      ...(config.localCompaction ? {
        beginLocalCompaction: compaction.compact,
        bindLocalCompaction,
        compactingAfter: compaction.compactingAfter,
        compactionDividers: compaction.dividers,
      } : {}),
      compactThread: () => {
        if (config.localCompaction) {
          compactSink.current?.();
          return;
        }
        setChatPrefs({
          ...createDefaultEmbedChatPrefs({ language: deps.defaultLanguageCode }),
          extra: extraOffFromCatalog(catalogTools),
          view: config.view,
          thinking: config.thinking,
          ...resetChromePrefsFromDeploy({
            density: config.density,
            effort: config.effort,
            searchEngine: config.searchEngine,
            toolbar: config.toolbar,
            scrollbars: config.scrollbars,
            scroll: config.scroll?.mode,
          }),
        });
        newThread();
      },
      undo: () => {},
      redo,
      toolControl: config.toolControl,
      contactEmail: config.contactEmail,
      themes: config.themes,
      trialCommands: config.trialCommands,
      paletteQuery,
      paletteFromDraft,
      setComposerDraft,
      bindComposerDraft,
      composerDraftBound,
      exportThread,
      bindThreadExport,
      threadExportBound,
      syncPalette,
    }),
    [
      chatPrefs,
      tenantAllowsWeb,
      showByok,
      showModels,
      catalog,
      catalogTools,
      sessionKey,
      hasSessions,
      hasArtifacts,
      newThread,
      redo,
      config.allowUserServers,
      config.allowAddForm,
      config.providerLabel,
      config.agentLabel,
      config.agentSurface,
      config.showContextMeter,
      config.meterModel,
      config.servers,
      config.view,
      config.thinking,
      config.density,
      config.effort,
      config.searchEngine,
      config.toolbar,
      config.scrollbars,
      deps.mcpOps,
      deps.resolveLanguage,
      deps.defaultLanguageCode,
      deps.onOpenSessions,
      config.toolControl,
      config.contactEmail,
      config.themes,
      config.trialCommands,
      config.localCompaction,
      bindLocalCompaction,
      compaction.compact,
      compaction.compactingAfter,
      compaction.dividers,
      config.availableModels,
      paletteQuery,
      paletteFromDraft,
      setComposerDraft,
      bindComposerDraft,
      composerDraftBound,
      exportThread,
      bindThreadExport,
      threadExportBound,
      syncPalette,
    ],
  );

  const panes = composerMenu ? (
    deps.renderMenuPanes?.({
      kind: composerMenu,
      models: config.availableModels,
      defaultModel: config.defaultModel,
      modelPicker: config.modelPicker,
      providerSeed,
      mcpSeed,
      onClose: () => {
        setComposerMenu(null);
        setProviderSeed(undefined);
        setMcpSeed(undefined);
      },
    }) ?? null
  ) : null;

  return {
    prefsApi,
    panes,
    getLanguage,
    getModel,
    getDisabledTools,
    getEnableWebSearch,
    getMcpSession,
    getEffort,
    getSearchEngine,
    requestMessages: compaction.requestMessages,
    setWebSearch: (on: boolean) => setChatPrefs((p) => ({ ...p, webSearch: on })),
  };
}

/**
 * Model id the session starts on. When the curated default is the model the
 * Auto preset resolves to, the session starts on Auto (empty): the toolbar
 * reads "auto", the Auto row is selected, and the turn sends no
 * X-Digi-Model, so the server runs its default (that same model). Mirrors
 * the embed client's `sessionModelSeed` (#6326). Otherwise the curated
 * default, else the first available id.
 */
export function initialStockSessionModel(
  config: Pick<StockChatPrefsConfig, "defaultModel" | "availableModels" | "modelPicker">,
): string {
  const named = config.defaultModel?.trim() || "";
  const auto =
    config.modelPicker?.presets.find((preset) => preset.id === "auto")?.model.trim() || "";
  if (named && auto && named === auto) return "";
  return config.defaultModel ?? config.availableModels[0] ?? "";
}

export function StockChatPrefsHost({
  value,
  children,
  panes,
}: {
  value: EmbedChatPrefsApi;
  children: ReactNode;
  panes: ReactNode;
}) {
  return (
    <EmbedChatPrefsProvider value={value}>
      {children}
      {panes}
    </EmbedChatPrefsProvider>
  );
}
