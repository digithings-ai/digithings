"use client";

import { Fragment, type ReactNode } from "react";
import { countAgentSurface, type EmbedChatPrefsApi } from "../stock/embed-chat-prefs";
import { connectedToolIsOn, countToolSurface } from "../stock/tool-surface";
import { DigichatContextMeter } from "./digichat-context-meter";
import { DigichatUsageMeter } from "./digichat-usage-meter";

/**
 * Plain-text composer footer for the digichat skin. One row of
 * slash-separated facts on the left — agent or model, provider, tools, MCP,
 * language, in that order — and one meter on the right. Clicking the model
 * opens the full settings menu; the tools and MCP counts open their
 * read-only lists.
 *
 * The backend chip is a backend indicator, so it is a button only where BYOK
 * is on the table (`showByok`) and the host named the backend that serves the
 * chat (`providerLabel`). The label is the host's: this package holds no
 * provider vocabulary, and a host that cannot name the backend shows no
 * chip rather than a wrong one.
 */
export function DigichatComposerToolbar({ prefs }: { prefs: EmbedChatPrefsApi }) {
  const sessionModel = prefs.prefs.model.trim();
  // The chip names the session model. The bar sizes to the model the turn
  // sends (`meterModel`), including a bring-your-own-key binding.
  const modelLabel = sessionModel || "auto";
  const meterModel = prefs.meterModel?.trim() || sessionModel;
  const providerLabel = prefs.providerLabel?.trim() ?? "";
  // The backend is named whenever the host named one — a Foundry tenant is
  // served by its `foundry` backend, not by the house model provider. It is a
  // button only where the tenant can switch it.
  const showProvider = providerLabel.length > 0;
  // A hosted agent owns its model: the slot names the agent instead, as
  // plain text, wherever the visitor cannot pick a model.
  const agentLabel = prefs.agentLabel?.trim() ?? "";
  const showAgent = !prefs.showModels && agentLabel.length > 0;

  // Connected MCP servers and the tools inside them: one ticket server with
  // five tools reads "5 tools / 1 MCP", not "5 MCPs". The rows come from the
  // same expansion `/tools` renders (`../stock/tool-surface`), so the count
  // and the list behind it cannot disagree. Per-tool toggles live in
  // prefs.extra (tool id -> off); a row follows its own switch. An agent
  // surface (the agent's live definition) replaces the config-derived rows.
  const toolSwitch = {
    digisearch: prefs.hasDigisearch,
    vault: prefs.hasVault,
    webSearch: prefs.tenantAllowsWeb,
    extraToolOn: prefs.extraToolOn,
  };
  const counts = prefs.agentSurface
    ? countAgentSurface(prefs.agentSurface)
    : countToolSurface(prefs.mcpServers, {
        isOn: (id) => connectedToolIsOn(id, toolSwitch),
        isToolOn: prefs.extraToolOn,
      });
  const toolTotal = counts.tools;

  // The row is a list of facts separated by slashes. Build the list and
  // join it, so a tenant that has no model (or no provider) never leaves a
  // dangling separator at the front.
  const items: ReactNode[] = [];

  if (prefs.showModels) {
    items.push(
      <button
        key="model"
        type="button"
        className="aui-composer-meta aui-composer-meta-action"
        onClick={prefs.openModels}
        aria-label="Open models"
      >
        {modelLabel}
      </button>,
    );
  } else if (showAgent) {
    items.push(
      <span key="agent" className="aui-composer-meta" data-slot="aui_composer-agent">
        {agentLabel}
      </span>,
    );
  }

  if (showProvider) {
    items.push(
      prefs.showByok ? (
        <button
          key="provider"
          type="button"
          className="aui-composer-meta aui-composer-meta-action"
          onClick={() => prefs.openByok()}
          aria-label="Open provider menu"
        >
          {providerLabel}
        </button>
      ) : (
        <span key="provider" className="aui-composer-meta">
          {providerLabel}
        </span>
      ),
    );
  }

  if (counts.tools > 0) {
    items.push(
      <button
        key="tools"
        type="button"
        className="aui-composer-meta aui-composer-meta-action"
        onClick={() => prefs.openTools()}
        aria-label="Open tools"
      >
        {counts.tools} tool{counts.tools === 1 ? "" : "s"}
      </button>,
    );
  }

  if (counts.servers > 0) {
    items.push(
      <button
        key="mcp"
        type="button"
        className="aui-composer-meta aui-composer-meta-action"
        onClick={() => prefs.openMcp()}
        aria-label="Open MCP servers"
      >
        {counts.servers} MCP{counts.servers === 1 ? "" : "s"}
      </button>,
    );
  }

  items.push(
    <button
      key="language"
      type="button"
      className="aui-composer-meta aui-composer-meta-action"
      onClick={() => prefs.openLanguage()}
      aria-label="Open response language"
    >
      {prefs.trialCommands ? prefs.prefs.language : prefs.prefs.language.slice(0, 2).toUpperCase()}
    </button>,
  );

  return (
    <div data-slot="aui_composer-toolbar-inner" className="aui-composer-toolbar-inner">
      {items.map((item, index) => (
        <Fragment key={index}>
          {index > 0 ? (
            <span className="aui-composer-meta-sep" aria-hidden>
              /
            </span>
          ) : null}
          {item}
        </Fragment>
      ))}
      <span className="aui-composer-meta-spacer" aria-hidden />
      {/* A gate budget outranks the context estimate: it is the number that
          stops the visitor, and it is available even when the backend
          reports no token usage at all (a Foundry agent). A zero budget is
          not a meter, so it falls through to the context slot. */}
      {prefs.usage && prefs.usage.limit > 0 ? (
        <DigichatUsageMeter usage={prefs.usage} />
      ) : prefs.showContextMeter ? (
        <DigichatContextMeter
          model={meterModel}
          toolCount={toolTotal + prefs.catalogTools.length}
          // An agent reports usage only once a turn completes; until then
          // there is nothing true to draw.
          hideUntilReported={showAgent}
          latestTurnOnly={prefs.trialCommands}
        />
      ) : null}
    </div>
  );
}
