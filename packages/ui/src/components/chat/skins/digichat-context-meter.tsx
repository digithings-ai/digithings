"use client";

import { useAuiState } from "@assistant-ui/react";

import {
  CONTEXT_BAR_CELLS,
  computeContextShares,
} from "./digichat-context-meter-shares";
import { meterTone } from "./digichat-meter-tone";

/**
 * Context used, as the segmented digichat cube bar. The bar is the same
 * one that used to sit inside the breakdown card: its lit span is the
 * fraction of the model's window the last turn sent, coloured by
 * system/tools/user. Hovering (or focusing) the bar opens the legend.
 *
 * The provider reports only the prompt total (inputTokens). The system /
 * tools / user split is therefore an estimate: user text is counted from the
 * thread, tool schemas get a flat per-tool allowance, and the remainder is
 * the system prompt. Values carry a `~` so the card never implies precision
 * the backend does not send.
 *
 * The split itself lives in `digichat-context-meter-shares.ts`: the three
 * quantities are a partition of the reported total, so no share can print
 * above 100 and the three always describe the same turn.
 */

export const CONTEXT_WINDOWS: Record<string, number> = {
  "deepseek/deepseek-v4.1-flash-1017": 1_048_576,
  "deepseek/deepseek-v4.1-flash": 1_048_576,
  "openai/gpt-oss-120b": 128_000,
  "openai/gpt-6-luna": 1_050_000,
  "google/gemini-3.5-flash-lite": 1_000_000,
  "z-ai/glm-5.3-flash": 1_048_576,
  "z-ai/glm-5.3": 1_000_000,
  "qwen/qwen3.8-flash": 1_000_000,
  "qwen/qwen3.8-27b": 262_144,
  "google/gemma-4-31b-it": 262_144,
  "google/gemini-3.8-flash": 1_048_576,
  "xiaomi/mimo-v2.6-flash": 1_048_576,
  "xiaomi/mimo-v2.6-pro": 1_048_576,
  "minimax/minimax-m3": 200_000,
  "z-ai/glm-4.7-flash": 200_000,
  // models.dev context_window for gpt-5.6-terra (bare Foundry id and the openai/ slug).
  "gpt-5.6-terra": 1_050_000,
  "openai/gpt-5.6-terra": 1_050_000,
  // The OpenAI models an Azure AI Foundry agent is usually deployed on. A
  // deployment whose id is not listed here gets no bar at all (see the
  // unknown-window rule below).
  "gpt-4o": 128_000,
  "gpt-4o-mini": 128_000,
  "gpt-4.1": 1_047_576,
  "gpt-4.1-mini": 1_047_576,
  "gpt-4.1-nano": 1_047_576,
  "o3": 200_000,
  "o3-mini": 200_000,
  "o4-mini": 200_000,
  "gpt-5": 400_000,
  "gpt-5-mini": 400_000,
  "gpt-5-nano": 400_000,
};

/**
 * Tokens for a model id that has its own window. A built-in key such as
 * `constructor` is not one.
 */
export function contextWindowFor(modelId: string): number | undefined {
  const id = modelId.trim();
  if (!id || !Object.hasOwn(CONTEXT_WINDOWS, id)) return undefined;
  return CONTEXT_WINDOWS[id];
}

const format = (n: number): string =>
  n >= 1_000_000
    ? `${(n / 1_000_000).toFixed(1)}m`
    : n >= 1000
      ? `${(n / 1000).toFixed(1)}k`
      : String(n);

const textOf = (message: unknown): string => {
  const parts = (message as { content?: unknown; parts?: unknown })?.parts;
  if (Array.isArray(parts)) {
    return parts
      .filter(
        (part): part is { type: string; text: string } =>
          typeof part === "object" &&
          part !== null &&
          (part as { type?: unknown }).type === "text" &&
          typeof (part as { text?: unknown }).text === "string",
      )
      .map((part) => part.text)
      .join("");
  }
  const content = (message as { content?: unknown })?.content;
  return typeof content === "string" ? content : "";
};

export function DigichatContextMeter({
  model,
  toolCount = 0,
  hideUntilReported = false,
  latestTurnOnly = false,
}: {
  model: string;
  /** Connected MCP + catalog tool count, used for the schema estimate. */
  toolCount?: number;
  /** Draw nothing until a turn reports usage, instead of an empty grid. */
  hideUntilReported?: boolean;
  /** A turn without usage clears the prior turn’s reading. */
  latestTurnOnly?: boolean;
}) {
  // Select primitives, never a fresh object: useAuiState compares with
  // Object.is, and a new `{input, userChars}` every render loops forever.
  const reportedInput = useAuiState((s) => {
    const messages = s.thread.messages;
    for (let index = messages.length - 1; index >= 0; index -= 1) {
      const custom = (
        messages[index]?.metadata as {
          custom?: { usage?: { inputTokens?: unknown } };
        }
      )?.custom;
      if (typeof custom?.usage?.inputTokens === "number") {
        return custom.usage.inputTokens;
      }
      if (latestTurnOnly && messages[index]?.role === "assistant") break;
    }
    return undefined;
  });
  // The model the backend says it served the turn with. A tenant whose
  // session model is empty (a Foundry agent) is named here instead.
  const reportedModel = useAuiState((s) => {
    const messages = s.thread.messages;
    for (let index = messages.length - 1; index >= 0; index -= 1) {
      const custom = (
        messages[index]?.metadata as {
          custom?: { usage?: { inputTokens?: unknown }; model?: unknown };
        }
      )?.custom;
      if (
        typeof custom?.usage?.inputTokens === "number" &&
        typeof custom.model === "string"
      ) {
        return custom.model;
      }
      if (latestTurnOnly && messages[index]?.role === "assistant") break;
    }
    return undefined;
  });
  const userChars = useAuiState((s) => {
    let total = 0;
    for (const message of s.thread.messages) {
      if ((message as { role?: string }).role === "user") {
        total += textOf(message).length;
      }
    }
    return total;
  });

  // A report with its own window is the model that served the turn.
  // A report with no window leaves the session model, so tenantb keeps the
  // bar. The house session is empty until digigraph reports an id.
  const reported = reportedModel?.trim() || "";
  const session = model.trim();
  const activeModel =
    reported && contextWindowFor(reported) !== undefined ? reported : session;
  const window = contextWindowFor(activeModel);
  // No bar without a known window: the fill is a fraction of it.
  if (window === undefined) return null;
  if (hideUntilReported && reportedInput === undefined) return null;

  // No fabricated fill: until a turn reports usage the grid stays empty.
  const input = reportedInput ?? 0;
  const label = `${format(input)} / ${format(window)} tokens`;
  // The same amber/orange/red scale the usage meter uses: a full context is
  // as much a limit as a spent turn budget. The tone tints the bar only; the
  // legend keeps the system/tools/user colours that explain the split.
  const tone = meterTone(window > 0 ? input / window : 0);

  // The three shares are a partition of the reported total, so no share
  // can print above 100 and the printed numbers describe the same turn.
  const {
    systemTokens,
    toolTokens,
    userTokens,
    systemPct: sysPct,
    toolPct: toolPct,
    userPct: userPct,
    systemCells: sysCells,
    toolCells: toolCells,
    userCells: userCells,
  } = computeContextShares({ input, userChars, toolCount, window });

  return (
    <span className={`aui-context-meter-wrap ${tone}`.trim()}>
      <span
        className="aui-context-meter"
        role="img"
        tabIndex={0}
        aria-label={`Context ${label}`}
      >
        {Array.from({ length: CONTEXT_BAR_CELLS }, (_, index) => {
          const tone =
            index < sysCells
              ? "is-system"
              : index < sysCells + toolCells
                ? "is-tools"
                : index < sysCells + toolCells + userCells
                  ? "is-user"
                  : "";
          return (
            <span
              key={index}
              className={tone ? `aui-context-bar-cell ${tone}` : "aui-context-bar-cell"}
            />
          );
        })}
      </span>
      <span className="aui-context-card" role="tooltip">
        <span className="aui-context-card-row aui-context-card-total">
          <span>Context</span>
          <span>
            {format(input)} / {format(window)}
          </span>
        </span>
        <span className="aui-context-card-row">
          <span className="aui-context-legend">
            <span className="aui-context-swatch is-system" aria-hidden />
            System
          </span>
          <span>
            ~{format(systemTokens)} · {sysPct}%
          </span>
        </span>
        <span className="aui-context-card-row">
          <span className="aui-context-legend">
            <span className="aui-context-swatch is-tools" aria-hidden />
            Tools
          </span>
          <span>
            ~{format(toolTokens)} · {toolPct}%
          </span>
        </span>
        <span className="aui-context-card-row">
          <span className="aui-context-legend">
            <span className="aui-context-swatch is-user" aria-hidden />
            User
          </span>
          <span>
            ~{format(userTokens)} · {userPct}%
          </span>
        </span>
      </span>
    </span>
  );
}
