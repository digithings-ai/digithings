/**
 * Backend vocabulary for the digichat surfaces.
 *
 * The app owns the provider names; the UI package renders whatever label
 * the host hands it. `packages/ui` cannot import app code, so a provider id
 * hardcoded there would be a second, silently drifting copy of this list.
 *
 * Every label is a backend name: a routing id, a backend type or an agent's
 * own name. A tenant-configured string may hide a slot (empty); it may not
 * rename the backend or the agent. Where the backend names nothing, the
 * slot is empty, never a display-only stand-in.
 */

import type { BYOKProvider } from "./byok-providers";

/** The house backend every digichat surface falls back to. */
export const HOUSE_BACKEND_ID = "cheaperinference";

/**
 * Whether a configured chrome label hides its slot. Only an empty string
 * hides; any other configured value is ignored so it cannot rename the
 * backend string the status bar prints.
 */
function hidesSlot(configured?: string): boolean {
  return configured !== undefined && configured.trim() === "";
}

/**
 * The backend that serves a chat right now, as a display label.
 *
 * An own-key provider wins when the session carries one; an empty
 * `providerLabel` hides the chip; otherwise the backend type for a hosted
 * backend (`foundry`), else the house backend. A non-empty configured
 * string is not used: it may hide, never rename. Provider ids are lowercase
 * routing names and the composer chip shows routing names, so the label is
 * the id itself.
 */
export function backendLabel(
  byokProvider: BYOKProvider | null | undefined,
  backendType?: string,
  configured?: string,
): string {
  const own = byokProvider?.trim();
  if (own) return own;
  if (hidesSlot(configured)) return "";
  // A Foundry tenant is answered by its own agent, not by the house model
  // provider: naming the house backend there would be a lie.
  if (backendType === "foundry") return "foundry";
  return HOUSE_BACKEND_ID;
}

/**
 * The agent slot label, or undefined where there is no hosted agent. Only a
 * Foundry backend has one. An empty configured `agentLabel` hides the slot;
 * otherwise the slot is the agent's own name as Foundry reports it, and
 * empty until that lands. A non-empty configured string may not rename it.
 */
export function agentSlotLabel(
  backendType?: string,
  configured?: string,
  agentName?: string,
): string | undefined {
  if (backendType !== "foundry") return undefined;
  if (hidesSlot(configured)) return "";
  if (typeof agentName !== "string" || agentName.trim() === "") return undefined;
  return agentName;
}
