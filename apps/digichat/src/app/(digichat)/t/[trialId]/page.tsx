/**
 * `/t/[trialId]` — the per-trial entry point (DigiChat 2.7.1).
 *
 * One shared container serves many trials, so the trial id in the path names
 * the Foundry agent. The page fails closed on anything that is not a 32-hex
 * lowercase id: an unknown/malformed trial is a 404, never a fallback agent.
 */
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { HomeStockClient } from "../../home-stock-client";
import { resolveRouteClientConfig } from "@/lib/route-client-config";
import { getDigichatConfig, getPrimaryDeployment } from "@/lib/deploy-config/loader";
import { isTrialId } from "@/lib/trial-agent";

export const dynamic = "force-dynamic";

export async function generateMetadata(): Promise<Metadata> {
  // The deployment's chrome.title names the trial. "digichat trial" is the
  // neutral fallback when it is unset. A config error keeps the page
  // renderable rather than 500ing metadata.
  let title = "digichat trial";
  try {
    const deployment = getPrimaryDeployment(getDigichatConfig());
    const configured = deployment?.chrome?.title?.trim();
    if (configured) title = configured;
  } catch {
    // keep fallback
  }
  return {
    title,
    description: "Trial chat.",
    robots: { index: false, follow: false },
  };
}

export default async function TrialPage({
  params,
}: {
  params: Promise<{ trialId?: string | string[] }>;
}) {
  const raw = (await params).trialId;
  const trialId = typeof raw === "string" ? raw : "";
  if (!isTrialId(trialId)) notFound();

  // Host-independent by design: this is a single-purpose container, and the
  // primary deployment is the whole config. A config read error renders the
  // default client config rather than 500ing the page; the chat POST still
  // fails closed on any trial whose backend has no agentNameTemplate.
  let deployment = null;
  try {
    deployment = getPrimaryDeployment(getDigichatConfig());
  } catch {
    deployment = null;
  }
  const client = resolveRouteClientConfig({ mode: "product", deployment });

  return <HomeStockClient clientConfig={client} trialId={trialId} />;
}
