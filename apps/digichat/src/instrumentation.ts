export async function register() {
  if (process.env.NEXT_RUNTIME !== "nodejs") return;
  // Fail closed on the dev password provider in a production environment.
  // Runs before every other initializer: no database, license or migration work
  // starts on a deployment that is misconfigured this way.
  const { assertDevAuthDisabledInProduction, assertAuthSecretUsable } = await import(
    "@/lib/startup-env-guards"
  );
  assertDevAuthDisabledInProduction();
  // Fail closed on a missing/public AUTH_SECRET (the .env.example placeholder)
  // before anything signs or accepts a session.
  assertAuthSecretUsable();
  const { warnTrustedProxiesUnset } = await import("@/lib/embed-ip-rate-limit");
  warnTrustedProxiesUnset();
  // Fail closed on invalid digichat.yaml / DIGICHAT_EMBED_TENANTS before serving.
  const { initDigichatConfigAtStartup } = await import(
    "@/lib/deploy-config/loader"
  );
  initDigichatConfigAtStartup();
  // Customer-license verification: pure local crypto, never touches the
  // network, never throws (fail-open). Must run before the AUTO_MIGRATE
  // early-return below, which is the common-case exit.
  const { initLicenseStateAtStartup } = await import("@/lib/license/state");
  initLicenseStateAtStartup();
  // 24h heartbeat sender: schedules timers and fires one attempt
  // fire-and-forget. Unlicensed containers never start a timer.
  const { startLicenseHeartbeat } = await import("@/lib/license/heartbeat");
  startLicenseHeartbeat();
  if (process.env.DIGICHAT_AUTO_MIGRATE !== "1") return;
  const { runMigrate } = await import("@/lib/migrate");
  await runMigrate();
}
