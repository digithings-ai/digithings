import { p } from "@/lib/base-path";

const VISITOR_COOKIE = "digichat-trial-visitor";
const CONVERSATION_ID = /^conv_[A-Za-z0-9_-]{1,123}$/;
const VISITOR_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const MAX_CONVERSATIONS = 4096;

// The trial client only keeps the ID for the current page. Keep a bounded
// registry in this process and refuse to resume IDs we can no longer verify.
const owners = new Map<string, string>();

export function isTrialConversationId(id: string): boolean {
  return CONVERSATION_ID.test(id);
}

export function trialVisitorId(req: Request): string | undefined {
  for (const cookie of req.headers.get("cookie")?.split(";") ?? []) {
    const prefix = VISITOR_COOKIE + "=";
    const entry = cookie.trim();
    if (!entry.startsWith(prefix)) continue;
    const id = entry.slice(prefix.length);
    return VISITOR_ID.test(id) ? id : undefined;
  }
}

export function trialVisitorCookie(req: Request, id: string): string {
  const secure = process.env.NODE_ENV === "production" || new URL(req.url).protocol === "https:";
  return `${VISITOR_COOKIE}=${id}; Path=${p("/api/chat")}; HttpOnly; SameSite=Lax${secure ? "; Secure" : ""}`;
}

export function rememberTrialConversation(id: string, scope: string): void {
  if (!isTrialConversationId(id)) throw new Error("Foundry returned an invalid trial conversation ID");
  if (owners.has(id)) throw new Error("Foundry reused a trial conversation ID");
  owners.set(id, scope);
  if (owners.size > MAX_CONVERSATIONS) {
    const oldest = owners.keys().next().value;
    if (oldest !== undefined) owners.delete(oldest);
  }
}

export function ownsTrialConversation(id: string, scope: string): boolean {
  if (owners.get(id) !== scope) return false;
  owners.delete(id);
  owners.set(id, scope);
  return true;
}
