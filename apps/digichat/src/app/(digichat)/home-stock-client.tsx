"use client";

/**
 * Anonymous / memory app shell: stock Thread → POST /api/chat.
 * persistence=memory: useRemoteThreadListRuntime + SessionMemoryThreadListAdapter
 * and ThreadListPrimitive sidebar (inside the runtime provider).
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useChat } from "@ai-sdk/react";
import type { UIMessage } from "ai";
import { AssistantChatTransport, useAISDKRuntime } from "@assistant-ui/ai-sdk";
import {
  useAuiState,
  useRemoteThreadListRuntime,
  type AssistantRuntime,
} from "@assistant-ui/react";
import {
  ProductStockShell,
  buildProductRuntimeAdapters,
} from "@/components/stock/product-shell";
import { SiteRails } from "@/components/stock/site-rails";
import { MemoryThreadListSidebar } from "@/components/stock/memory-thread-list-sidebar";
import {
  ArtifactsPanel,
  StockChatPrefsHost,
  useStockChatPrefs,
} from "@digithings-ai/ui/chat/stock";
import { p } from "@/lib/base-path";
import type { DigichatClientConfig } from "@/lib/deploy-config";
import { conversationIdFromParts } from "@/lib/ui-stream-parts";
import { toStockChatPrefsConfig, withTrialAgentSurface } from "@/lib/route-client-config";
import { refreshTrialAgentSurface, useAgentSurface } from "@/hooks/use-agent-surface";
import {
  setPendingForceTool,
  setPendingTurnMode,
  takePendingForceTool,
  takePendingTurnMode,
  takePendingWebSearchForce,
} from "@/lib/pending-chat-headers";
import { omitForcedCatalogIds } from "@/lib/deploy-config/force-tool";
import {
  isPrivateMode,
  privateModeHeaderEntries,
  seedPrivateMode,
} from "@/lib/product-slash-commands";
import {
  SessionMemoryThreadListAdapter,
  memoryThreadStorageKey,
} from "@/lib/session-memory-thread-list";
import { skinOwnsPageChrome } from "@digithings-ai/ui/chat/skins";
import { PresentationFrame } from "@/components/stock/presentation-frame";
import { EmbedComposerMenu, type ComposerMenuKind } from "@/components/stock/embed-composer-menu";
import {
  connectedMcpConfigs,
  mcpSessionOverlayHeaderValue,
  replaceMcpConfig,
} from "@/components/stock/embed-mcp-flow";
import {
  DEFAULT_LANGUAGE_CODE,
  detectBrowserLanguageCode,
  tryResolveLanguageInput,
} from "@/lib/languages";

/** Prefs deps: the same app functions at both call sites below (WS4 Step 3). */
const PREFS_DEPS = {
  defaultLanguageCode: DEFAULT_LANGUAGE_CODE,
  detectLanguage: detectBrowserLanguageCode,
  resolveLanguage: tryResolveLanguageInput,
  mcpOps: {
    replace: replaceMcpConfig,
    connected: connectedMcpConfigs,
    headerValue: mcpSessionOverlayHeaderValue,
  },
  renderMenuPanes: (menu: {
    kind: ComposerMenuKind;
    models: readonly string[];
    defaultModel?: string;
    modelPicker?: {
      presets: readonly { id: string; label: string; model: string }[];
      groups: readonly { provider: string; models: readonly { id: string; label: string }[] }[];
      showFullList: boolean;
    };
    providerSeed?: string;
    mcpSeed?: string;
    onClose: () => void;
  }) => (
    <EmbedComposerMenu
      kind={menu.kind}
      models={menu.models}
      defaultModel={menu.defaultModel}
      picker={menu.modelPicker}
      onClose={menu.onClose}
      providerSeed={menu.providerSeed}
      mcpSeed={menu.mcpSeed}
    />
  ),
};



/**
 * Prefs config for this shell. A `/t/{trialId}` page reads its Foundry
 * agent's tools once per mount and opts into the deployment's context meter.
 */
function useShellPrefsConfig(clientConfig: DigichatClientConfig, trialId?: string) {
  const agentSurface = useAgentSurface(trialId ? { kind: "trial", trialId } : null);
  const base = toStockChatPrefsConfig(clientConfig);
  return trialId ? withTrialAgentSurface(base, clientConfig, agentSurface) : base;
}

function useShellThreadRuntime(
  clientConfig: DigichatClientConfig,
  sessionKey: string,
  getLanguage: () => string,
  getModel: () => string | undefined,
  getDisabledTools: () => string,
  getEnableWebSearch: () => boolean,
  getMcpSession: () => string | undefined,
  getEffort: () => string | undefined,
  getSearchEngine: () => string | undefined,
  redoRef: { current: () => void } | null,
  redoByThread?: { current: Map<string, () => void> },
  threadId?: string,
  trialId?: string,
  requestMessages?: (messages: UIMessage[]) => UIMessage[],
  resetConversationRef?: { current: () => void },
) {
  const conversationId = useRef<string | undefined>(undefined);
  const conversationToken = useRef<string | undefined>(undefined);
  const transport = useMemo(
    () =>
      // eslint-disable-next-line react-hooks/refs -- the transport reads conversationId/conversationToken in its send-time callback
      new AssistantChatTransport<UIMessage>({
        api: p("/api/chat"),
        credentials: "include",
        fetch: trialId
          ? (async (input: RequestInfo | URL, init?: RequestInit) => {
              const res = await fetch(input, init);
              const tok = res.headers.get("x-external-conversation-token")?.trim();
              if (tok) conversationToken.current = tok;
              return res;
            }) as typeof fetch
          : undefined,
        prepareSendMessagesRequest: ({ messages, id, body, headers }) => {
          const h = new Headers(headers as HeadersInit | undefined);
          const externalConversation = trialId ? conversationId.current : undefined;
          if (externalConversation) {
            h.set("X-External-Conversation", externalConversation);
            if (conversationToken.current) {
              h.set("X-External-Conversation-Token", conversationToken.current);
            }
          }
          const threadKey = typeof id === "string" && id ? id : sessionKey;
          h.set("X-Digichat-Session", threadKey);
          const turnMode = takePendingTurnMode(threadKey);
          if (turnMode) h.set("X-Digi-Turn-Mode", turnMode);
          // Slash remainder-force is armed on prefs sessionKey (`app:anon`),
          // not the AI SDK chat `id` (#3741 review).
          const forceTool = takePendingForceTool(sessionKey);
          if (forceTool && !turnMode) h.set("X-Digi-Force-Tool", forceTool);
          h.set("X-Digi-Run-Id", crypto.randomUUID());
          // Read at send time, not captured at mount: the transport is frozen on
          // first render (#1339) and `/private` may flip the flag afterwards.
          const privateHeader = privateModeHeaderEntries(isPrivateMode());
          if (privateHeader) h.set(privateHeader[0], privateHeader[1]);
          const lang = getLanguage().trim();
          if (lang && (trialId || lang !== "en")) h.set("X-Digi-Language", lang);
          const model = getModel()?.trim();
          if (model) h.set("X-Digi-Model", model);
          const forceWeb = takePendingWebSearchForce(sessionKey);
          if (getEnableWebSearch() || forceWeb) {
            h.set("X-Digi-Enable-Web-Search", "1");
          }
          const disabled = omitForcedCatalogIds(
            getDisabledTools()
              .split(",")
              .map((s) => s.trim())
              .filter(Boolean),
            forceTool,
          );
          if (disabled.length) h.set("X-Digi-Disabled-Tools", disabled.join(","));
          const mcpSession = getMcpSession()?.trim();
          if (mcpSession) h.set("X-Digi-Mcp-Session", mcpSession);
          const effort = getEffort()?.trim().toLowerCase();
          if (effort === "low" || effort === "medium" || effort === "high") {
            h.set("X-Digi-Effort", effort);
          }
          const searchEngine = getSearchEngine()?.trim().toLowerCase();
          if (
            searchEngine === "auto" ||
            searchEngine === "internal" ||
            searchEngine === "exa" ||
            searchEngine === "tavily" ||
            searchEngine === "parallel" ||
            searchEngine === "firecrawl" ||
            searchEngine === "tinyfish"
          ) {
            h.set("X-Digi-Search-Engine", searchEngine);
          }
          return {
            body: {
              ...(typeof body === "object" && body !== null ? body : {}),
              id,
              messages: requestMessages?.(messages) ?? messages,
              // Per-trial routing (2.7.1): the server derives the agent name
              // from this id; the client never names an agent.
              ...(trialId ? { trialId } : {}),
            },
            headers: h,
          };
        },
      }),
    [sessionKey, getLanguage, getModel, getDisabledTools, getEnableWebSearch, getMcpSession, getEffort, getSearchEngine, trialId, requestMessages],
  );

  const chat = useChat<UIMessage>({
    transport,
    onData: (part) => {
      if (!trialId) return;
      const id = conversationIdFromParts([part]);
      if (id) conversationId.current = id;
      if (part.type === "data-agent-surface-refresh") refreshTrialAgentSurface(trialId);
    },
  });
  useEffect(() => {
    if (!resetConversationRef) return;
    resetConversationRef.current = () => {
      conversationId.current = undefined;
      conversationToken.current = undefined;
    };
  }, [resetConversationRef]);
  useEffect(() => {
    const run = () => {
      const key = chat.id || sessionKey;
      // Force-tool is send-only (#3466). Clear it before regenerate, and arm
      // the turn mode on the key prepareSendMessagesRequest will read.
      setPendingForceTool(sessionKey);
      if (key !== sessionKey) setPendingForceTool(key);
      setPendingTurnMode(key, "regenerate");
      void chat.regenerate();
    };
    if (redoRef) {
      redoRef.current = run;
      return;
    }
    // Each mounted thread keeps its own regenerate closure. Switching the
    // main thread does not remount earlier runtimes, so /redo looks up
    // the closure for the thread id on screen.
    if (!redoByThread || !threadId) return;
    const byThread = redoByThread.current;
    byThread.set(threadId, run);
    return () => {
      if (byThread.get(threadId) === run) byThread.delete(threadId);
    };
  }, [chat, redoByThread, redoRef, sessionKey, threadId]);
  const adapters = useMemo(
    () => buildProductRuntimeAdapters(clientConfig.features),
    [clientConfig.features],
  );
  return useAISDKRuntime(chat, { adapters });
}

function HomeStockClientSingle({
  clientConfig,
  userId,
  trialId,
}: {
  clientConfig: DigichatClientConfig;
  userId?: string;
  trialId?: string;
}) {
  const sessionKey = userId ? `app:${userId}` : "app:anon";
  const redoRef = useRef<() => void>(() => {});
  const runtimeRef = useRef<AssistantRuntime | null>(null);
  const resetConversationRef = useRef<() => void>(() => {});
  // REF-2882 DoD 4: this shell has no session store, so the panel opens in its
  // "no session" state rather than silently listing nothing.
  const [artifactsOpen, setArtifactsOpen] = useState(false);
  const openArtifacts = useCallback(() => setArtifactsOpen(true), []);
  const prefsConfig = useShellPrefsConfig(clientConfig, trialId);
  const prefs = useStockChatPrefs({
    config: prefsConfig,
    deps: { ...PREFS_DEPS, onOpenArtifacts: openArtifacts },
    sessionKey,
    hasSessions: false,
    hasArtifacts: clientConfig.features.artifacts !== false,
    newThread: () => {
      if (!trialId) return;
      const thread = runtimeRef.current?.thread;
      if (thread?.getState().isRunning) thread.cancelRun();
      resetConversationRef.current();
      thread?.reset();
    },
    redo: () => {
      redoRef.current();
    },
  });
  const runtime = useShellThreadRuntime(
    clientConfig,
    sessionKey,
    prefs.getLanguage,
    prefs.getModel,
    prefs.getDisabledTools,
    prefs.getEnableWebSearch,
    prefs.getMcpSession,
    prefs.getEffort,
    prefs.getSearchEngine,
    redoRef,
    undefined,
    undefined,
    trialId,
    prefs.requestMessages,
    resetConversationRef,
  );
  useEffect(() => {
    runtimeRef.current = runtime;
    return () => { runtimeRef.current = null; };
  }, [runtime]);

  const mode = clientConfig.chrome.mode;

  return (
    <StockChatPrefsHost value={prefs.prefsApi} panes={prefs.panes}>
      <div
        // `modal` portals its panel to `document.body` (see DigichatLauncher),
        // so this wrapper only sizes the page for the non-framed and sidebar
        // cases — `h-dvh` is right for both.
        className="flex h-dvh flex-col"
        data-chrome-mode={mode}
        data-persistence="none"
      >
        <SiteRails mode={mode} skin={clientConfig.chrome.skin} />
        <PresentationFrame mode={mode} clientConfig={clientConfig}>
          <div className="flex h-full min-h-0 w-full flex-1">
            <div className="flex min-w-0 flex-1 flex-col">
              <ProductStockShell
                runtime={runtime}
                clientConfig={clientConfig}
                persistence="none"
                sessionKey={sessionKey}
                headerSlot={null}
                onWebSearchChange={prefs.setWebSearch}
              />
            </div>
            {clientConfig.features.artifacts !== false ? (
                <ArtifactsPanel
                  conversationId={null}
                  open={artifactsOpen}
                  onClose={() => setArtifactsOpen(false)}
                />
            ) : null}
          </div>
        </PresentationFrame>

      </div>
    </StockChatPrefsHost>
  );
}

function HomeStockClientMemory({
  clientConfig,
  userId,
  trialId,
}: {
  clientConfig: DigichatClientConfig;
  userId?: string;
  trialId?: string;
}) {
  const sessionKey = userId ? `app:${userId}` : "app:anon";
  const redoByThread = useRef(new Map<string, () => void>());
  const runtimeRef = useRef<AssistantRuntime | null>(null);
  // REF-2882 DoD 1/4: the panel is scoped to one conversation, and the main
  // thread id is read at open time rather than subscribed per render - the
  // same ref `redo` already reads. null means "closed".
  const [artifactsConversation, setArtifactsConversation] = useState<string | null>(null);
  const openArtifacts = useCallback(() => {
    setArtifactsConversation(runtimeRef.current?.threads.getState().mainThreadId ?? null);
  }, []);
  const prefsConfig = useShellPrefsConfig(clientConfig, trialId);
  const prefs = useStockChatPrefs({
    config: prefsConfig,
    deps: { ...PREFS_DEPS, onOpenArtifacts: openArtifacts },
    sessionKey,
    hasSessions: true,
    hasArtifacts: clientConfig.features.artifacts !== false,
    newThread: () => {
      if (trialId) void runtimeRef.current?.threads.switchToNewThread();
    },
    redo: () => {
      const mainId = runtimeRef.current?.threads.getState().mainThreadId;
      if (!mainId) return;
      redoByThread.current.get(mainId)?.();
    },
  });
  const [memoryAdapter] = useState(
    () => new SessionMemoryThreadListAdapter(memoryThreadStorageKey("app", userId)),
  );

  const configRef = useRef(clientConfig);
  // eslint-disable-next-line react-hooks/refs -- useLatest for runtimeHook closures
  configRef.current = clientConfig;
  const sessionRef = useRef(sessionKey);
  // eslint-disable-next-line react-hooks/refs -- useLatest
  sessionRef.current = sessionKey;
  const getLanguageRef = useRef(prefs.getLanguage);
  // eslint-disable-next-line react-hooks/refs -- useLatest
  getLanguageRef.current = prefs.getLanguage;
  const getModelRef = useRef(prefs.getModel);
  // eslint-disable-next-line react-hooks/refs -- useLatest
  getModelRef.current = prefs.getModel;
  const getDisabledRef = useRef(prefs.getDisabledTools);
  // eslint-disable-next-line react-hooks/refs -- useLatest
  getDisabledRef.current = prefs.getDisabledTools;
  const getWebRef = useRef(prefs.getEnableWebSearch);
  // eslint-disable-next-line react-hooks/refs -- useLatest
  getWebRef.current = prefs.getEnableWebSearch;
  const getMcpRef = useRef(prefs.getMcpSession);
  // eslint-disable-next-line react-hooks/refs -- useLatest
  getMcpRef.current = prefs.getMcpSession;
  const getEffortRef = useRef(prefs.getEffort);
  // eslint-disable-next-line react-hooks/refs -- useLatest
  getEffortRef.current = prefs.getEffort;
  const getSearchEngineRef = useRef(prefs.getSearchEngine);
  // eslint-disable-next-line react-hooks/refs -- useLatest
  getSearchEngineRef.current = prefs.getSearchEngine;
  const requestMessages = prefs.requestMessages;
  const trialIdRef = useRef(trialId);
  // eslint-disable-next-line react-hooks/refs -- useLatest
  trialIdRef.current = trialId;

  const runtimeHook = useMemo(() => {
    return function useMemoryThreadRuntime() {
      const threadId = useAuiState((s) => s.threadListItem.id);
      return useShellThreadRuntime(
        configRef.current,
        sessionRef.current,
        () => getLanguageRef.current(),
        () => getModelRef.current(),
        () => getDisabledRef.current(),
        () => getWebRef.current(),
        () => getMcpRef.current(),
        () => getEffortRef.current(),
        () => getSearchEngineRef.current(),
        null,
        redoByThread,
        threadId,
        trialIdRef.current,
        requestMessages,
      );
    };
  }, [redoByThread, requestMessages]);

  const runtime = useRemoteThreadListRuntime({
    adapter: memoryAdapter,
    runtimeHook,
  });
  // eslint-disable-next-line react-hooks/refs -- /redo reads the live main thread
  runtimeRef.current = runtime;

  const mode = clientConfig.chrome.mode;

  return (
    <StockChatPrefsHost value={prefs.prefsApi} panes={prefs.panes}>
      <div
        className="flex h-dvh flex-col"
        data-chrome-mode={mode}
        data-persistence="memory"
      >
        <SiteRails mode={mode} skin={clientConfig.chrome.skin} />
        <PresentationFrame mode={mode} clientConfig={clientConfig}>
          <div className="flex h-full min-h-0 w-full flex-1">
            <div className="flex min-w-0 flex-1 flex-col">
              <ProductStockShell
                runtime={runtime}
                clientConfig={clientConfig}
                persistence="memory"
                sessionKey={sessionKey}
                sideSlot={<MemoryThreadListSidebar />}
                headerSlot={null}
                onWebSearchChange={prefs.setWebSearch}
              />
            </div>
            {clientConfig.features.artifacts !== false ? (
                <ArtifactsPanel
                  conversationId={artifactsConversation}
                  open={artifactsConversation !== null}
                  onClose={() => setArtifactsConversation(null)}
                />
            ) : null}
          </div>
        </PresentationFrame>

      </div>
    </StockChatPrefsHost>
  );
}

export function HomeStockClient({
  clientConfig,
  userId,
  trialId,
}: {
  clientConfig: DigichatClientConfig;
  userId?: string;
  /** `/t/[trialId]`: routes every turn to that trial's Foundry agent. */
  trialId?: string;
}) {
  // The embed seeds this from the tenant config. The stock shell has to as
  // well, or `/private` and `?private=1` never reach the chat header.
  useEffect(() => {
    const urlPrivate =
      typeof window !== "undefined" &&
      new URLSearchParams(window.location.search).get("private") === "1";
    seedPrivateMode({
      tenantOptIn: clientConfig.features.privateMode === true,
      urlPrivate,
    });
  }, [clientConfig.features.privateMode]);
  if (
    clientConfig.persistence === "memory" &&
    !skinOwnsPageChrome(clientConfig.chrome.skin)
  ) {
    return (
      <HomeStockClientMemory clientConfig={clientConfig} userId={userId} trialId={trialId} />
    );
  }
  return <HomeStockClientSingle clientConfig={clientConfig} userId={userId} trialId={trialId} />;
}
