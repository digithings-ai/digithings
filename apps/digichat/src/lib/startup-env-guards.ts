/**
 * Startup environment guards. Each one fails closed — it throws instead of
 * degrading — so a misconfigured deployment is a loud boot failure rather than a
 * confusing one that only shows up as a broken login at request time.
 *
 * Kept dependency-free so every startup entry point (`src/instrumentation.ts`,
 * `src/auth.ts`) can call it without pulling in Next.js or Auth.js.
 */

/**
 * True when the dev password provider is switched on. Trimmed so a value like
 * `"1\r"` from a CRLF `.env` file still counts as on.
 */
export function isDevAuthEnabled(
  env: NodeJS.ProcessEnv | Record<string, string | undefined> = process.env,
): boolean {
  return env.DIGICHAT_DEV_AUTH?.trim() === "1";
}

/**
 * NODE_ENV spellings that mean a production build. Next.js itself
 * always sets the exact string `production`, but operators,
 * orchestrators and container templates routinely pass `prod` or a
 * case variant — the dev password provider is just as dangerous
 * under any of those, so the guard must not read a different
 * spelling as "not production".
 */
const PRODUCTION_NODE_ENV_SPELLINGS = ["production", "prod"];

/**
 * True when NODE_ENV names a production build: `production`,
 * `prod`, or a case/whitespace variant of either (for example
 * `PRODUCTION`, `Production`, `" prod "`). Anything else —
 * `development`, `test`, `dev`, unset — is not production.
 */
export function isProductionLike(nodeEnv: string | undefined): boolean {
  if (nodeEnv === undefined) return false;
  return PRODUCTION_NODE_ENV_SPELLINGS.includes(nodeEnv.trim().toLowerCase());
}

/**
 * Throw when NODE_ENV is production-like and `DIGICHAT_DEV_AUTH=1`.
 *
 * The dev password provider compares against `DIGICHAT_DEV_PASSWORD` and falls
 * back to the literal string `dev` when that variable is empty or unset, then
 * issues a real session for `dev@digichat.local`. A credentials provider cannot
 * refuse on its own: `NODE_ENV` is a property of the build, not something it
 * can read per request, so the refusal belongs at startup next to the flag it
 * defends. Refusing silently would turn a deployment mistake into a login
 * nobody can explain.
 *
 * Call this at every entry point that can register the provider, and before
 * anything else runs — this is the earliest point at which the mistake is still
 * cheap to diagnose.
 */
export function assertDevAuthDisabledInProduction(
  env: NodeJS.ProcessEnv | Record<string, string | undefined> = process.env,
): void {
  if (!isProductionLike(env.NODE_ENV)) return;
  if (!isDevAuthEnabled(env)) return;
  throw new Error(
    "digichat refused to start: NODE_ENV is production-like (" +
      `${JSON.stringify(env.NODE_ENV)}) and DIGICHAT_DEV_AUTH is 1. ` +
      "The dev password provider is for local development only: it accepts " +
      "DIGICHAT_DEV_PASSWORD, falls back to the literal password \"dev\" when that " +
      "variable is unset, and issues a real session for it. " +
      "Remove DIGICHAT_DEV_AUTH (and DIGICHAT_DEV_PASSWORD) from the production environment.",
  );
}

/**
 * The repo `.env.example` ships `replace-with-openssl-rand-base64-32`, and the
 * documented first-run path copies it into `.env`. It is public, so a boot that
 * accepts it signs and encrypts every session with a value an attacker who read
 * the repository already knows. These values are refused.
 */
const AUTH_SECRET_PLACEHOLDERS = new Set([
  "replace-with-openssl-rand-base64-32",
]);

/**
 * Throw when the Auth.js session secret is unset or a shipped placeholder.
 *
 * `AUTH_SECRET` signs and encrypts every session cookie; an empty or public
 * value is a working install with a forgeable key. `NEXTAUTH_SECRET` is the
 * legacy alias and resolves exactly like `auth.ts`
 * (`AUTH_SECRET || NEXTAUTH_SECRET`). Fail closed at startup rather than serve
 * sessions that can be forged or decrypted.
 */
export function assertAuthSecretUsable(
  env: NodeJS.ProcessEnv | Record<string, string | undefined> = process.env,
): void {
  const secret = env.AUTH_SECRET?.trim() || env.NEXTAUTH_SECRET?.trim() || "";
  if (!secret) {
    throw new Error(
      "digichat refused to start: AUTH_SECRET is not set. " +
        "Set it to a random value: `openssl rand -base64 32`.",
    );
  }
  if (AUTH_SECRET_PLACEHOLDERS.has(secret)) {
    throw new Error(
      "digichat refused to start: AUTH_SECRET is the example placeholder " +
        `(${JSON.stringify(secret)}), which is public. ` +
        "Set it to a random value: `openssl rand -base64 32`.",
    );
  }
}
