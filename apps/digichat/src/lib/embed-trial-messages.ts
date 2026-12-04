/**
 * postMessage contract for the trial-form gate (see the design spec's Global
 * Constraints). Two minimal `{ type }` messages, strict origin checks in both
 * directions, never targetOrigin "*". No credentials cross the boundary.
 */

/**
 * The parent-site handshake. The wire names are a contract with the embedding
 * site, and the site's namespace is deployment config — never a name baked into
 * this repository, because this is public OSS and a client's brand does not
 * belong in it. The tenant sets `trialGateNamespace` (or the deploy's
 * equivalent key) and the embed then speaks `<namespace>:gated` out and
 * accepts `<namespace>:unlocked` in. A wrong or missing namespace fails
 * silently: the iframe posts, the parent never listens, and the only symptom
 * is a dead "trial form" link.
 */
export const DEFAULT_GATE_NAMESPACE = "digichat";

/** The `{ type }` this embed posts when the trial gate is raised. */
export function gatedMessageType(namespace: string = DEFAULT_GATE_NAMESPACE): string {
  return `${namespace}:gated`;
}

/** The `{ type }` an embedding site replies with once its trial form is done. */
export function unlockedMessageType(namespace: string = DEFAULT_GATE_NAMESPACE): string {
  return `${namespace}:unlocked`;
}

/** True only for a well-formed unlock message from the exact known parent origin. */
export function isUnlockedMessage(
  event: MessageEvent,
  parentOrigin: string | undefined,
  namespace: string = DEFAULT_GATE_NAMESPACE,
): boolean {
  if (!parentOrigin) return false;
  if (event.origin !== parentOrigin) return false;
  const data = event.data as { type?: unknown } | null;
  return !!data && data.type === unlockedMessageType(namespace);
}

/** Max token length accepted off the wire — {32-hex id}.{44-char base64 secret} plus slack. */
const MAX_UNLOCK_TOKEN_CHARS = 512;

/**
 * The chat-access token carried on an unlock message, or null when absent or implausible.
 * Call ONLY after isUnlockedMessage() has verified the origin — this performs no origin check,
 * so the origin rule stays in exactly one place.
 */
export function readUnlockToken(event: MessageEvent): string | null {
  const data = event.data as { token?: unknown } | null;
  if (!data || typeof data.token !== "string") return null;
  const token = data.token.trim();
  if (!token || token.length > MAX_UNLOCK_TOKEN_CHARS) return null;
  return token;
}

/** Caps mirrored by tenanta-web's sanitizer and re-validated by the trial backend. */
export const MAX_GATED_SESSION_ID_CHARS = 200;
export const MAX_GATED_QUESTIONS = 3;
export const MAX_GATED_QUESTION_CHARS = 2000;

export type GatedMessage = {
  type: string;
  sessionId?: string;
  questions?: string[];
};

/**
 * Build the gated message, carrying the chat context that prompted the gate so the
 * embedding site can record which questions drove a trial signup.
 *
 * Best-effort by design: a missing session id or empty transcript yields a bare
 * `{ type }` message rather than blocking the gate. Fields are capped here and again
 * on the receiving side.
 */
export function buildGatedMessage(
  sessionId: string | null | undefined,
  messages: ReadonlyArray<{ role: string; content: string }>,
  namespace: string = DEFAULT_GATE_NAMESPACE,
): GatedMessage {
  const id = (sessionId ?? "").trim().slice(0, MAX_GATED_SESSION_ID_CHARS);
  const questions = messages
    .filter((m) => m.role === "user")
    .map((m) => m.content.trim())
    .filter(Boolean)
    .slice(0, MAX_GATED_QUESTIONS)
    .map((q) => q.slice(0, MAX_GATED_QUESTION_CHARS));

  return {
    type: gatedMessageType(namespace),
    ...(id ? { sessionId: id } : {}),
    ...(questions.length ? { questions } : {}),
  };
}

/**
 * Fallback timeout (design spec, "Error handling & fallbacks"): from the moment
 * the embed posts `<namespace>:gated` to a parent — including a gate restored
 * at mount, which opens the form on a reload at the free-turn limit — a healthy
 * parent immediately covers the whole iframe with its own full-bleed overlay
 * (`position:absolute; inset:0; z-index:20`) and shows the form there.
 * If no `<namespace>:unlocked` reply arrives within this window — parent on an
 * old build, its JS threw, a CSP or extension blocked the listener — the embed
 * records that the parent did not answer. Since Chris's 4 Dec ruling the 8s
 * wait no longer changes the card or the notice copy: the notice keeps exactly
 * its two actions, so dismissing a slow host's dialog never strands the
 * visitor. The state is retained for a contact route; it is deliberately not
 * used to decide which card renders (see `resolveGateFallbackCard`).
 */
export const PARENT_GATE_TIMEOUT_MS = 8000;

export type GateFallbackInputs = {
  /** No channel to a parent exists at all (standalone, or embed missing `?host=`). */
  noParentChannel: boolean;
  /**
   * PARENT_GATE_TIMEOUT_MS elapsed after the gate request was posted with no
   * unlock reply. Kept as an input for callers that show a contact route; it
   * must not route the trial-form notice to the paywall card (see below).
   */
  parentUnresponsive: boolean;
};

export type GateFallbackCard = "paywall" | "placeholder";

/**
 * Which formReplacement card a locked trial-form embed should render.
 * "paywall" is the lockedContact mailto card — a real, actionable fallback
 * when there is no parent to talk to at all. "placeholder" is the notice left
 * under the host's form: two lines — "You've reached your 3 free questions."
 * and "Fill out the form to continue chatting." — with one action, the form
 * reopen (Chris's final copy correction, 4 Dec 2026). No trial link.
 *
 * A parent that has not answered yet stays on "placeholder". The old rule
 * downgraded it to the mailto card after 8s, which removed the only control
 * that can re-open the host's form — so a host that was merely slow (or whose
 * overlay the visitor had dismissed) left the visitor with no way back to the
 * form. The wait no longer changes which card is shown.
 */
export function resolveGateFallbackCard({
  noParentChannel,
}: GateFallbackInputs): GateFallbackCard {
  return noParentChannel ? "paywall" : "placeholder";
}
