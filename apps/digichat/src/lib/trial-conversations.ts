import { randomBytes, timingSafeEqual } from "node:crypto";

export const TRIAL_CONVERSATION_TOKEN_HEADER = "x-external-conversation-token";

const CONVERSATION_ID = /^conv_[A-Za-z0-9_-]{1,123}$/;
const CONTINUATION_TOKEN = /^[A-Za-z0-9_-]{32,128}$/;
const MAX_CONVERSATIONS = 4096;

type ConversationEntry = {
  scope: string;
  token: string;
};

// The trial client only keeps the ID and server-issued continuation token for
// the current page. Keep a bounded registry in this process and refuse to
// resume IDs we can no longer verify.
const owners = new Map<string, ConversationEntry>();

export function isTrialConversationId(id: string): boolean {
  return CONVERSATION_ID.test(id);
}

export function issueTrialConversationToken(): string {
  return randomBytes(24).toString("base64url");
}

export function readTrialConversationToken(req: Request): string | undefined {
  const raw = req.headers.get(TRIAL_CONVERSATION_TOKEN_HEADER)?.trim();
  return raw && CONTINUATION_TOKEN.test(raw) ? raw : undefined;
}

export function rememberTrialConversation(id: string, scope: string, token: string): void {
  if (!isTrialConversationId(id)) throw new Error("Foundry returned an invalid trial conversation ID");
  if (!CONTINUATION_TOKEN.test(token)) throw new Error("Invalid trial continuation token");
  if (owners.has(id)) throw new Error("Foundry reused a trial conversation ID");
  owners.set(id, { scope, token });
  if (owners.size > MAX_CONVERSATIONS) {
    const oldest = owners.keys().next().value;
    if (oldest !== undefined) owners.delete(oldest);
  }
}

export function ownsTrialConversation(
  id: string,
  scope: string,
  token: string | undefined,
): boolean {
  const entry = owners.get(id);
  if (!entry || entry.scope !== scope || !token) return false;
  const expected = Buffer.from(entry.token, "utf8");
  const actual = Buffer.from(token, "utf8");
  if (expected.length !== actual.length || !timingSafeEqual(expected, actual)) return false;
  owners.delete(id);
  owners.set(id, entry);
  return true;
}
