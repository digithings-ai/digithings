/**
 * Copied from `dashboard-api/src/access.ts` @ a5131a4bf0 (latest pre-R0 split).
 * Public subset: baseline desk only. The invite-only fx desk entry is omitted
 * because the public TUI never lists it (`isPublicDesk`).
 */
export type Tier = "free" | "brief" | "desk" | "studio" | "enterprise";
const TIER_RANK: Record<Tier, number> = { free: 0, brief: 1, desk: 2, studio: 3, enterprise: 4 };

export interface Caller {
  tier: Tier;
  groups: string[];
}

/** `granted` = usable; `locked` = visible but gated (shows `reason`); hidden nodes are omitted. */
export type Access = "granted" | "locked";

export interface Gate {
  /** Lowest tier that unlocks the node. Default: free. */
  tier?: Tier;
  /** Caller must belong to this group (in addition to the tier). */
  group?: string;
  /** When gated and not met: show as locked (teaser) or omit entirely. Default: locked. */
  hidden?: boolean;
}

interface BlockDef extends Gate { id: string; route: string }
interface PageDef extends Gate { path: string; label: string; status?: "wip" | "soon"; blocks: BlockDef[] }
interface DeskDef extends Gate { id: string; label: string; blurb: string; pages: PageDef[] }

const b = (id: string, route: string, gate: Gate = {}): BlockDef => ({ id, route, ...gate });
const PRO: Gate = { tier: "brief" };

export const DESKS: DeskDef[] = [
  {
    id: "baseline",
    label: "Baseline",
    blurb: "The house pipeline desk: brief, portfolio, pipeline and tools.",
    pages: [
      {
        path: "/brief", label: "Brief",
        blocks: [
          b("brief", "/brief"), b("decision", "/brief/decision"), b("risks", "/brief/risks"),
          b("signals", "/theses/signals", PRO), b("movers", "/allocations/enriched", PRO),
          b("live", "/kpis/live", PRO), b("pl-run-health", "/pipeline/runs/latest/health"),
        ],
      },
      {
        path: "/portfolio", label: "Portfolio",
        blocks: [
          b("portfolio", "/portfolio"), b("sleeves", "/allocations/enriched"), b("book", "/allocations"),
          b("movers", "/allocations/enriched", PRO), b("drawdown", "/performance/drawdown", PRO), b("nav", "/nav-series", PRO),
          b("benchmarks", "/benchmarks", PRO),
        ],
      },
      { path: "/portfolio/holdings", label: "Holdings", blocks: [b("holdings", "/allocations/enriched"), b("dossier", "/dossier/{ticker}")] },
      { path: "/portfolio/attribution", label: "Attribution", ...PRO, blocks: [b("attribution", "/attribution")] },
      { path: "/portfolio/ledger", label: "Ledger", ...PRO, blocks: [b("ledger", "/ledger"), b("cash", "/ledger/cash")] },
      { path: "/portfolio/tearsheet", label: "Tearsheet", ...PRO, blocks: [b("performance", "/performance"), b("navtable", "/nav-series"), b("benchmarks", "/benchmarks")] },
      { path: "/portfolio/theses", label: "Theses", blocks: [b("theses", "/theses"), b("signals", "/theses/signals", PRO)] },
      {
        path: "/pipeline", label: "Pipeline",
        blocks: [
          b("pl-run-health", "/pipeline/runs/latest/health"), b("sh-pipeline-chip", "/pipeline/runs/latest"),
          b("pl-narrative", "/pipeline/runs/latest/narrative"),
          b("pl-canvas", "/pipeline/runs/latest/graph", PRO), b("pl-node-document", "/pipeline/runs/latest/nodes/selected/document", PRO),
          b("pl-call-trace", "/pipeline/runs/latest/trace", PRO), b("pl-artifacts", "/pipeline/runs/latest/artifacts", PRO),
        ],
      },
      {
        // digitrace Traces tab (DIG-2661, ADR-0036 section 9). Gated like the
        // existing pipeline call trace: the money and content-adjacent reads
        // are not a free surface.
        path: "/observability/traces", label: "Traces", ...PRO,
        blocks: [
          b("tr-explore", "/traces"), b("tr-cost", "/traces/cost"), b("tr-detail", "/traces/{trace_id}"),
        ],
      },
      { path: "/strategies", label: "Strategies", status: "wip", ...PRO, blocks: [b("st-kpis", "/strategies/summary"), b("st-catalog", "/strategies"), b("st-deployments", "/strategies/deployments")] },
      { path: "/strategies/detail", label: "Detail", status: "wip", ...PRO, blocks: [b("st-overview", "/strategies/default"), b("st-parameters", "/strategies/default/parameters"), b("st-track-record", "/strategies/default/performance"), b("st-runs", "/strategies/default/runs")] },
      { path: "/strategies/deploy", label: "Deploy", status: "wip", tier: "desk", blocks: [b("st-targets", "/strategies/targets"), b("st-deploy-flow", "/strategies/deploy-flow"), b("st-deploy-draft", "/strategies/default/deploy-draft")] },
      // Coming soon: listed in the sidebar, no blocks until built.
      { path: "/tools/terminal", label: "Terminal", status: "soon", blocks: [] },
      { path: "/tools/gloomberb", label: "Gloomberb", status: "soon", blocks: [] },
      { path: "/tools/vela", label: "Vela", status: "soon", blocks: [] },
      {
        path: "/tools/digichat", label: "digichat", status: "wip", ...PRO,
        blocks: [
          b("ch-sessions", "/chat/sessions"), b("ch-thread", "/chat/sessions/current"),
          b("ch-transcript", "/chat/sessions/current/messages"), b("ch-composer", "/chat/sessions/current"),
          b("ch-rename", "/chat/sessions/{id}"), b("ch-send", "/chat/sessions/{id}/messages"),
        ],
      },
      {
        path: "/settings", label: "Settings",
        blocks: [
          b("se-prefs", "/settings/prefs"), b("se-desk", "/settings/desk"),
          b("se-integrations", "/settings/integrations"), b("se-keys", "/settings/keys"),
          b("se-key", "/settings/keys/{id}"),
          b("sh-desks", "/desks"), b("sh-spine", "/desks/active/spine"), b("sh-features", "/features"),
        ],
      },
      { path: "/settings/paper", label: "Paper", ...PRO, blocks: [b("se-brokers", "/settings/brokers"), b("se-brokers-connect", "/settings/brokers/connect")] },
    ],
  },
];
