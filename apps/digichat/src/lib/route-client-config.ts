/**
 * Unified route client-config resolution (single-route plan, Step 2).
 *
 * The three routes used to assemble their configs three different ways:
 * product projected the deploy config, embed merged the verified tenant with
 * URL overrides, baseline inlined a narrow literal from the default config.
 * All three now go through this module.
 *
 * Pure + client-safe by construction: everything arrives as inputs. Callers
 * keep their own header/FS/env IO (deploy reads, tenant verification), so
 * this file bundles safely into client components too.
 */

import {
  clientConfigFromDeployment,
  clientConfigFromEmbedTenant,
  DEFAULT_CLIENT_CONFIG,
} from "./deploy-config";
import type { DigichatDeployment } from "./deploy-config/schema";
import type { EmbedTenantClientConfig } from "./embed-client-config";
import type { DigichatClientConfig } from "./deploy-config";
import type { StockChatPrefsConfig } from "@digithings-ai/ui/chat/stock";
import { isEmbedHexColor } from "./embed-accent-style";
import { isPaletteId } from "@digithings-ai/ui/theme";
import { parseEmbedThemeParam } from "./embed-theme-messages";
import { agentSlotLabel, backendLabel } from "./provider-label";
import { contextMeterEnabled } from "./session-model-seed";
import type { AgentSurface } from "@digithings-ai/ui/chat/stock";
import { toolControlFor } from "./tool-control";

/**
 * One call per route: product projects the primary deployment, embed
 * projects the verified tenant, catalog resolves the default config.
 */
export function resolveRouteClientConfig(
  input:
    | { mode: "product"; deployment: DigichatDeployment | null | undefined }
    | { mode: "embed"; tenant: EmbedTenantClientConfig }
    | { mode: "catalog" },
): DigichatClientConfig {
  switch (input.mode) {
    case "product":
      return clientConfigFromDeployment(input.deployment ?? null);
    case "embed":
      return clientConfigFromEmbedTenant(input.tenant);
    case "catalog":
      return DEFAULT_CLIENT_CONFIG;
  }
}

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

/**
 * Embed seeded-tenant merge, moved verbatim from app/(digichat)/embed/page.
 *
 * The host's URL overrides (theme / welcome / placeholder / suggestions /
 * accent) seed the first paint too: the client hook applies them post-mount,
 * which would otherwise let the generic default copy ("Ask a question") and
 * other unconfigured values flash before the configured ones landed. Never
 * show a placeholder that is not configured.
 */
export function resolveEmbedSeededTenant(
  tenant: EmbedTenantClientConfig,
  params: Record<string, string | string[] | undefined>,
): {
  seeded: EmbedTenantClientConfig;
  urlTheme: ReturnType<typeof parseEmbedThemeParam>;
} {
  const urlTheme = parseEmbedThemeParam(first(params.theme));
  const uiWelcome = first(params.welcome);
  const uiPlaceholder = first(params.placeholder);
  const rawSuggestions = first(params.suggestions);
  const uiSuggestions = rawSuggestions
    ? (() => {
        try {
          const parsed = JSON.parse(rawSuggestions) as unknown;
          if (Array.isArray(parsed)) {
            return parsed.filter(
              (s): s is string => typeof s === "string" && s.trim().length > 0,
            );
          }
        } catch {
          /* fall through to the pipe-separated form */
        }
        return rawSuggestions
          .split("|")
          .map((s) => s.trim())
          .filter(Boolean);
      })()
    : undefined;
  const uiAccent = isEmbedHexColor(first(params.accent))
    ? first(params.accent)
    : undefined;
  const uiAccentForeground = isEmbedHexColor(first(params.accentForeground))
    ? first(params.accentForeground)
    : undefined;
  const themedCfg =
    urlTheme && urlTheme !== tenant.theme
      ? { ...tenant, theme: urlTheme }
      : tenant;
  const tenantPaletteNamed = (() => {
    const id = tenant.palette?.trim().toLowerCase();
    return Boolean(id && id !== "default" && isPaletteId(id));
  })();
  const seededCfg = {
    ...themedCfg,
    ...(uiWelcome ? { welcome: uiWelcome } : {}),
    ...(uiPlaceholder ? { placeholder: uiPlaceholder } : {}),
    ...(uiSuggestions && uiSuggestions.length
      ? { suggestions: uiSuggestions }
      : {}),
    ...(tenantPaletteNamed && !(uiAccent && uiAccentForeground) ? { accent: null } : {}),
    ...(uiAccent && uiAccentForeground
      ? { accent: { color: uiAccent, foreground: uiAccentForeground } }
      : {}),
  };
  return { seeded: seededCfg, urlTheme };
}

const LOCAL_COMPACTION_BACKENDS: ReadonlySet<DigichatClientConfig["backendType"]> = new Set([
  "digigraph", "openai-completions", "openai-responses", "anthropic", "google-vertex",
]);

/**
 * Narrow prefs config shared by the two StockChatPrefsHost call sites
 * (home-stock-client Single/Memory and baseline-client). Previously two
 * identical 12-field literals; one function now.
 */
export function toStockChatPrefsConfig(
  clientConfig: DigichatClientConfig,
): StockChatPrefsConfig {
  return {
    catalog: clientConfig.tools.catalog,
    servers: clientConfig.mcp.servers,
    defaultLanguage: clientConfig.chrome.defaultLanguage,
    contactEmail: clientConfig.chrome.contactEmail,
    themes: clientConfig.chrome.themes,
    // On by default wherever the client resends the whole thread. Foundry and
    // the thread-owning protocols keep their history server-side, so a local
    // cut there would only change what is drawn. `false` opts a deployment out.
    localCompaction: clientConfig.features.localCompaction !== false &&
      clientConfig.chrome.skin === "digichat" &&
      LOCAL_COMPACTION_BACKENDS.has(clientConfig.backendType),
    defaultModel: clientConfig.models.default,
    availableModels: clientConfig.models.available,
    modelPicker: clientConfig.models.picker,
    allowModelPicker:
      clientConfig.models.allowPicker === true ||
      clientConfig.features.modelPicker === true,
    view: clientConfig.features.view,
    thinking: clientConfig.features.thinking,
    density: clientConfig.features.density,
    effort: clientConfig.features.effort,
    searchEngine: clientConfig.gate.searchEngine,
    toolbar: clientConfig.chrome.toolbar,
    scrollbars: clientConfig.chrome.scrollbars,
    scroll: clientConfig.chrome.scroll,
    tenantAllowsWeb: clientConfig.gate.webSearch === true,
    showByok: clientConfig.gate.showByok === true,
    // These surfaces have no BYOK state of their own — the provider menu
    // they render cannot activate an own key — so the chat runs on its
    // configured backend: `foundry` for a Foundry deployment, else the house
    // one. An empty `providerLabel` hides the badge; a non-empty one does
    // not rename the backend string.
    providerLabel: backendLabel(null, clientConfig.backendType, clientConfig.chrome.providerLabel),
    agentLabel: agentSlotLabel(clientConfig.backendType, clientConfig.chrome.agentLabel),
    allowUserServers: clientConfig.mcp.allowUserServers,
    allowAddForm: clientConfig.mcp.allowAddForm,
    toolControl: toolControlFor({
      backendType: clientConfig.backendType,
      lockSessionControls: clientConfig.gate.lockSessionControls === true,
      allowUserToggle: clientConfig.tools.allowUserToggle,
    }),
  };
}

/**
 * The `/t/{trialId}` overlay on the stock prefs config: the agent's live
 * tools and MCP servers, the context meter the deployment opted into, and
 * the agent's model to size it. Only a trial page gets it, so the house app
 * keeps the toolbar it had.
 */
export function withTrialAgentSurface(
  config: StockChatPrefsConfig,
  clientConfig: DigichatClientConfig,
  agentSurface: AgentSurface | null,
): StockChatPrefsConfig {
  return {
    ...config,
    trialCommands: true,
    showContextMeter: contextMeterEnabled(clientConfig.gate.showContextMeter, clientConfig.slug),
    agentLabel: agentSlotLabel(
      clientConfig.backendType,
      clientConfig.chrome.agentLabel,
      agentSurface?.agent,
    ),
    ...(agentSurface ? { agentSurface } : {}),
    ...(agentSurface?.model ? { meterModel: agentSurface.model } : {}),
  };
}
