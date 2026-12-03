"use client";

/**
 * Product surface: assistant-ui Thread (skin from deploy config) against POST /api/chat.
 * Feature flags / suggestions / chrome copy come from deployment client config.
 * Styling is the selected official assistant-ui template (`chrome.skin`).
 *
 * Every surface that rides this shell (embed, standalone, panels) also gets
 * the universal DigiChat boot animation: the loader mounts as an overlay
 * above the shell until it settles, then fades out and unmounts. The boot's
 * settle signal (see @digithings-ai/ui chat/boot-signal) also releases copy
 * choreography that waits for it.
 */

import { startWarmup, getWarmupServiceNames } from "@/lib/warmup-gate";
import { usePaintsNamedPalette } from "@/lib/use-painted-palette";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  AuiConfig,
  CompositeAttachmentAdapter,
  SimpleImageAttachmentAdapter,
  SimpleTextAttachmentAdapter,
  Suggestions,
  WebSpeechDictationAdapter,
  WebSpeechSynthesisAdapter,
  type AssistantRuntime,
  type AttachmentAdapter,
  type DictationAdapter,
  type SpeechSynthesisAdapter,
} from "@assistant-ui/react";

import type { ComposerLayout } from "@digithings-ai/ui/chat/thread";
import {
  resolveBootLabVariant,
  type BootLabVariant,
} from "@digithings-ai/ui/chat/boot-lab";
import {
  SuggestionCycleProvider,
  useSuggestionCycle,
  useThreadActivity,
} from "@digithings-ai/ui/chat/suggestions";
import {
  DIGI_CHAT_READY_EVENT,
  getDigichatWarmupPhase,
  hasDigichatReady,
  resolveHandoff,
  signalDigichatBootStep,
  signalDigichatRevealed,
  type DigichatHandoff,
} from "@digithings-ai/ui/chat/boot-signal";
import type { DigichatClientConfig, DigichatClientFeatures } from "@/lib/deploy-config";
import { DEFAULT_CLIENT_CONFIG } from "@/lib/deploy-config";
import { useExternalThemeHandler } from "@digithings-ai/ui";
import { applyDeploymentThemePolicy } from "@/lib/palette-prefs";
import {
  effectiveReasoningMode,
  effectiveToolCallsMode,
} from "@/lib/view-modes";
import {
  skinOwnsPageChrome,
} from "@digithings-ai/ui/chat/skins";
import { useEmbedChatPrefsOptional } from "@digithings-ai/ui/chat/stock";
import {
  type StockSendGateHandlers,
} from "@digithings-ai/ui/chat/stock";
import {
  type DeployUiValue,
} from "@digithings-ai/ui/chat/stock";
import {
  type SkinChromeValue,
} from "@digithings-ai/ui/chat/stock";

import { bootRequestSuppressed } from "./boot-request";
import { DigiChatHost } from "./digichat-host";

/** Minimum cube sweep before the boot parks (keeps the contour visible). */
const BOOT_MIN_MS = 1400;
/** Overlay fade before the settled boot unmounts. */
const BOOT_FADE_MS = 320;



export type ProductShellProps = {
  runtime: AssistantRuntime;
  clientConfig?: DigichatClientConfig;
  /** Override welcome headline (URL ?welcome= wins in embed). */
  welcome?: string;
  suggestions?: readonly string[];
  placeholder?: string;
  className?: string;
  headerSlot?: ReactNode;
  footerSlot?: ReactNode;
  /** Rendered inside the runtime provider (e.g. memory thread list). */
  sideSlot?: ReactNode;
  /** Persistence mode — none|memory|server (server history is host-owned). */
  persistence?: DigichatClientConfig["persistence"];
  /**
   * Optional pre-send intercept (embed free-tier / BYOK hold). When shouldHold
   * returns true, Composer submit is swallowed and POST /api/chat is not fired.
   */
  sendGate?: StockSendGateHandlers | null;
  /**
   * Host / thread key for X-Digi-Force-Tool (must match takePendingForceTool).
   * When set and chrome.mode is `app`, tools.catalog renders above the Thread.
   * Embed / modal / sidebar use slash commands instead (#3733).
   */
  sessionKey?: string;
  /** localStorage scope for web search; defaults to sessionKey. */
  webSearchScope?: string;
  onWebSearchChange?: (enabled: boolean) => void;
  /** Explicit composer layout for the digichat skin (else expanded). */
  composerLayout?: ComposerLayout;
  /**
   * Boot-lab variant threaded from the embed server (local iteration). When
   * set, the overlay renders that alternate on first paint — no classic pass.
   */
  bootLabVariant?: string | null;
};

/** Adapters accepted by useAISDKRuntime / RuntimeAdapterProvider (attachments). */
export type ProductRuntimeAdapters = {
  attachments?: AttachmentAdapter;
  dictation?: DictationAdapter;
  speech?: SpeechSynthesisAdapter;
};

/** Build assistant-ui runtime adapters from deploy feature flags. */
export function buildProductRuntimeAdapters(
  features: DigichatClientFeatures,
): ProductRuntimeAdapters {
  const adapters: ProductRuntimeAdapters = {};
  if (features.attachments) {
    adapters.attachments = new CompositeAttachmentAdapter([
      new SimpleImageAttachmentAdapter(),
      new SimpleTextAttachmentAdapter(),
    ]);
  }
  if (features.dictation) {
    adapters.dictation = new WebSpeechDictationAdapter();
  }
  if (features.speech) {
    adapters.speech = new WebSpeechSynthesisAdapter();
  }
  return adapters;
}



/**
 * Mount the selected assistant-ui Thread with deploy-config adapters and chrome.
 * Caller owns AssistantChatTransport → POST /api/chat (never baseline-chat).
 *
 * Persistence:
 * - none → single thread (typical embed)
 * - memory → host passes useRemoteThreadListRuntime + sideSlot
 *   (SessionMemoryThreadListAdapter / ThreadListPrimitive sidebar)
 * - server → host uses ChatShell /api/conversations (auth session)
 */
export function ProductStockShell({
  runtime,
  persistence,
  clientConfig,
  welcome,
  suggestions,
  placeholder,
  className,
  headerSlot,
  footerSlot,
  sideSlot,
  sendGate = null,
  sessionKey,
  webSearchScope,
  onWebSearchChange,
  composerLayout,
  bootLabVariant,
}: ProductShellProps) {
  const cfg = clientConfig ?? DEFAULT_CLIENT_CONFIG;
  const features = cfg.features;
  const mode = persistence ?? cfg.persistence;
  const adapters = useMemo(() => buildProductRuntimeAdapters(features), [features]);
  const chatPrefs = useEmbedChatPrefsOptional();
  const view = chatPrefs?.prefs.view ?? features.view;
  const thinking = chatPrefs?.prefs.thinking ?? features.thinking;
  const reasoningMode = effectiveReasoningMode(view, thinking);
  const toolCallsMode = effectiveToolCallsMode(view);

  const applyThemePolicy = useCallback(() => {
    applyDeploymentThemePolicy({
      defaultMode: cfg.chrome.theme,
      defaultPalette: cfg.chrome.palette,
      allowedThemes: cfg.chrome.themes,
      fixedDefaultMode: Boolean(cfg.chrome.fixedDefaultMode),
    });
  }, [cfg.chrome.fixedDefaultMode, cfg.chrome.palette, cfg.chrome.theme, cfg.chrome.themes]);

  useEffect(() => {
    applyThemePolicy();
  }, [applyThemePolicy]);

  useExternalThemeHandler(applyThemePolicy);

  // Boot animation lifecycle: sweep, park after BOOT_MIN_MS, fade, unmount.
  // A document that already settled (soft navigation, warm container) starts
  // skipped: replaying the boot would flash the loader over a live chat.
  // A configured `none` is an opt-out (white-label deployments such as
  // DataTap): the `?boot=` lab knob must not bring a cover back over it.
  const requestedBoot =
    cfg.chrome.loading === "none" ? "none" : (bootLabVariant ?? cfg.chrome.loading ?? null);
  const bootSuppressed = bootRequestSuppressed(requestedBoot);
  // `none` settles before paint, so the overlay never mounts.
  const bootAlreadyReady =
    bootSuppressed || (typeof document !== "undefined" && hasDigichatReady());
  const [bootReady, setBootReady] = useState(bootAlreadyReady);
  const [bootDone, setBootDone] = useState(bootAlreadyReady);
  const [bootHidden, setBootHidden] = useState(bootAlreadyReady);
  // Set when the boot is skipped (already-settled document or an instant
  // ready) so the handoff choreography stays off too - nothing should replay.
  const bootSkippedRef = useRef(bootAlreadyReady);
  // The boot UI renders client-side only, after the skip window: an instant
  // ready means there is nothing to load, and a warm refresh must not flash
  // the chain before the skip lands. Lab knobs show it immediately.
  const [bootVisible, setBootVisible] = useState(false);
  const [serviceNames, setServiceNames] = useState<string[]>(["auth", "assistant"]);
  // The hero-banner cover is the standard boot now (the same animation the
  // digithings.ai shell shows on /chat/<slug>). `?boot=` / the `bootLabVariant`
  // prop still wins, then the deployment's `chrome.loading`; `classic` opts
  // back into the pre-banner welcome loader.
  const [bootVariant] = useState<BootLabVariant | null>(() =>
    bootSuppressed ? null : resolveBootLabVariant(requestedBoot),
  );

  // Transition lab switch: `?handoff=` picks how the boot hands off to the
  // chat (reveal / type / drift / beat). Resolved after mount so the SSR
  // markup never depends on the URL.
  const [handoff, setHandoff] = useState<DigichatHandoff | null>(null);

  // Handoff demos must show the real crossfade (the lab boot ordinarily skips
  // the fade with data-instant + an instant unmount).
  const handoffLive = Boolean(
    handoff && (handoff.reveal || handoff.type || handoff.drift || handoff.beat),
  );

  // The bottom-up entrance plays on every load - skipped boots included:
  // the hero should always build up from the composer, never cut in.
  // Derived from bootDone rather than a state flip in an effect
  // (react-hooks/set-state-in-effect).
  const bootRevealed = bootDone;

  // Boot completes once the minimum choreography time has passed AND every
  // chat service reports ready via /api/embed/warmup. A fast ready probe
  // (warm container) skips the loader. On timeout the chat is revealed anyway.
  useEffect(() => {
    let cancelled = false;
    const started = performance.now();
    const lab = /[?&](boot|bootdelay|bootfail|handoff|hero)=/.test(window.location.search);
    void startWarmup().then(() => {
      if (cancelled) return;
      setServiceNames([...getWarmupServiceNames()]);
      const fast =
        performance.now() - started <= 600 && getDigichatWarmupPhase() === "ready";
      if (fast && !lab) {
        bootSkippedRef.current = true;
        setBootReady(true);
        setBootDone(true);
        setBootHidden(true);
        return;
      }
      const remain = Math.max(0, BOOT_MIN_MS - (performance.now() - started));
      window.setTimeout(() => {
        if (!cancelled) setBootReady(true);
      }, remain);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  // Ready that lands almost immediately (warm container) means the chat was
  // not really loading: skip the choreography instead of replaying it.
  // Lab knobs (?boot=/?bootdelay=/?bootfail=/?handoff=/?hero=) keep the boot
  // visible for demos even on warm loads.
  useEffect(() => {
    if (bootDone) return;
    if (/[?&](boot|bootdelay|bootfail|handoff|hero)=/.test(window.location.search)) {
      return;
    }
  if (hasDigichatReady() && getDigichatWarmupPhase() === "ready") {
    bootSkippedRef.current = true;
    // Defer setState out of the synchronous effect body -
    // react-hooks/set-state-in-effect.
    queueMicrotask(() => {
      setBootDone(true);
      setBootHidden(true);
    });
    return;
  }
    const startedAt = performance.now();
    const onReady = () => {
      if (performance.now() - startedAt <= 600 && getDigichatWarmupPhase() === "ready") {
        bootSkippedRef.current = true;
        setBootDone(true);
        setBootHidden(true);
      }
    };
    window.addEventListener(DIGI_CHAT_READY_EVENT, onReady, { once: true });
    return () => window.removeEventListener(DIGI_CHAT_READY_EVENT, onReady);
  }, [bootDone]);

  useEffect(() => {
    if (bootHidden) return;
  if (/[?&](boot|bootdelay|bootfail|handoff|hero)=/.test(window.location.search)) {
    // Defer setState out of the synchronous effect body -
    // react-hooks/set-state-in-effect.
    queueMicrotask(() => setBootVisible(true));
    return;
  }
    const timer = setTimeout(() => setBootVisible(true), 600);
    return () => clearTimeout(timer);
  }, [bootHidden]);

  useEffect(() => {
    if (!bootDone) return;
    const timer = setTimeout(
      () => setBootHidden(true),
      bootVariant && !handoffLive ? 0 : BOOT_FADE_MS,
    );
    return () => clearTimeout(timer);
  }, [bootDone, bootVariant, handoffLive]);

  // Boot-lab switch: `?boot=<variant>` swaps the classic choreography for a
  // short alternate (local iteration only; unknown values keep classic).
  // The embed route threads the value from the server so the classic loader
  // never paints first (the outline bleed); the URL fallback covers surfaces
  // that mount without the prop. Resolved once in the state initializer above
  // (no effect needed: react-hooks/set-state-in-effect).

  useEffect(() => {
    // Defer setState out of the synchronous effect body -
    // react-hooks/set-state-in-effect.
    queueMicrotask(() => setHandoff(resolveHandoff()));
  }, []);

  // The overlay starts fading: release the handoff choreography (hero
  // re-entry, welcome takeover) and let listeners know.
  useEffect(() => {
    if (!bootDone) return;
    signalDigichatRevealed();
  }, [bootDone]);

  // Real boot milestone: the product shell mounted with its chat runtime.
  useEffect(() => {
    signalDigichatBootStep("runtime");
  }, []);

  const deployUi = useMemo<DeployUiValue>(
    () => ({
      reasoning: reasoningMode,
      toolCalls: toolCallsMode,
      view,
      thinking,
      userAlign:
        cfg.chrome.skin === "digichat" ? "left" : cfg.chrome.transcript.userAlign,
    }),
    [
      reasoningMode,
      toolCallsMode,
      view,
      thinking,
      cfg.chrome.skin,
      cfg.chrome.transcript.userAlign,
    ],
  );

  // Starter chips: the tenant defines the list, the screen shows four at a
  // time and cycles the rest (see @digithings-ai/ui/chat/suggestions). One
  // boundary for every surface — the embedding, the standalone app, the tenant
  // panels — because every skin reads the capped group from here: the stock
  // skin through `auiConfig.suggestions`, the gallery and base skins through
  // `skinChrome.suggestions`.
  const definedChips = useMemo<readonly string[]>(
    () => (suggestions?.length ? suggestions : cfg.chrome.suggestions) ?? [],
    [suggestions, cfg.chrome.suggestions],
  );
  // The cycle holds still once the visitor has left the fresh empty state, so
  // the prompts never move under the cursor or under someone composing.
  const activity = useThreadActivity(runtime);
  const suggestionCycle = useSuggestionCycle(definedChips, {
    stopped: activity.started || activity.typed,
  });
  const chips = suggestionCycle.visible;

  // The brand accent is the default look: a painted palette brings its own.
  const paintsPalette = usePaintsNamedPalette();
  const brandAccent = paintsPalette ? null : cfg.chrome.accent;

  const skinChrome = useMemo<SkinChromeValue>(
    () => ({
      skin: cfg.chrome.skin,
      theme: cfg.chrome.theme,
      mode: cfg.chrome.mode,
      title: cfg.chrome.title,
      welcome: welcome?.trim() || cfg.chrome.welcome,
      welcomeBody: cfg.chrome.welcomeBody ?? [],
      placeholder: placeholder?.trim() || cfg.chrome.placeholder,
      suggestions: chips,
      accent: brandAccent,
      modelPicker: features.modelPicker || cfg.models.allowPicker,
      pageContext: features.pageContext,
      attribution: cfg.chrome.attribution,
    }),
    [
      cfg.chrome.skin,
      cfg.chrome.theme,
      cfg.chrome.mode,
      cfg.chrome.title,
      cfg.chrome.welcome,
      cfg.chrome.welcomeBody,
      cfg.chrome.placeholder,
      brandAccent,
      cfg.chrome.attribution,
      features.modelPicker,
      features.pageContext,
      cfg.models.allowPicker,
      welcome,
      placeholder,
      chips,
    ],
  );

  const headline =
    welcome?.trim() ||
    cfg.chrome.welcome?.trim() ||
    cfg.chrome.title?.trim() ||
    "Ask the stack.";
  const inputPlaceholder =
    placeholder?.trim() || cfg.chrome.placeholder || "Send a message...";

  // Real deployment facts for the boot chain - the same values the chat runs
  // on, so the loader never claims counts the deployment does not have.
  const bootFacts = useMemo(
    () => ({
      starters: skinChrome.suggestions.length,
      model: cfg.models.default,
      models: cfg.models.available.length,
      toolLabels: cfg.tools.catalog.map((tool) => tool.label ?? tool.id),
      mcpServers: cfg.mcp.servers.length,
      backend: cfg.backendType,
      services: serviceNames,
    }),
    [
      skinChrome.suggestions,
      cfg.models.default,
      cfg.models.available,
      cfg.tools.catalog,
      cfg.mcp.servers,
      cfg.backendType,
      serviceNames,
    ],
  );

  const auiConfig = useMemo(
    () =>
      AuiConfig({
        ...(chips.length > 0 ? { suggestions: Suggestions([...chips]) } : {}),
      }),
    [chips],
  );

  const ownsPage = skinOwnsPageChrome(cfg.chrome.skin);
  const accentStyle = brandAccent
    ? ({
        ["--accent" as string]: brandAccent.color,
        ["--accent-foreground" as string]: brandAccent.foreground,
      } as const)
    : undefined;

  // Beat handoff: hold the settled frame (the final check) a beat longer
  // before the fade starts.
  const onBootSettled = () => {
    if (handoff?.beat) {
      setTimeout(() => setBootDone(true), 220);
      return;
    }
    setBootDone(true);
  };

  return (
    <SuggestionCycleProvider value={suggestionCycle}>
      <DigiChatHost
        runtime={runtime}
        auiConfig={auiConfig}
        adapters={adapters}
        sendGate={sendGate}
        clientConfig={cfg}
        features={features}
        deployUi={deployUi}
        skinChrome={skinChrome}
        reasoningMode={reasoningMode}
        toolCallsMode={toolCallsMode}
        view={view}
        thinking={thinking}
        mode={mode}
        headline={headline}
        chips={chips}
        inputPlaceholder={inputPlaceholder}
        bootVisible={bootVisible}
        bootHidden={bootHidden}
        bootDone={bootDone}
        bootReady={bootReady}
        bootVariant={bootVariant}
        handoff={handoff}
        handoffLive={handoffLive}
        bootRevealed={bootRevealed}
        bootFacts={bootFacts}
        onBootSettled={onBootSettled}
        accentStyle={accentStyle}
        ownsPage={ownsPage}
        sideSlot={sideSlot}
        headerSlot={headerSlot}
        footerSlot={footerSlot}
        sessionKey={sessionKey}
        webSearchScope={webSearchScope}
        onWebSearchChange={onWebSearchChange}
        className={className}
        composerLayout={composerLayout}
      />
    </SuggestionCycleProvider>
  );
}
