/**
 * TearsheetDocument model + builders — the multi-page A4 paper-update
 * document (digiquant paper-update L1, 2026-11-23).
 *
 * PAGE ORDER (decided): the portfolio page first, then one page per
 * sub-strategy. The payload is TearsheetData-schema-shaped (per-strategy
 * keys stay the 1.4 field names: initial_capital, final_equity,
 * net_profit_pct, max_drawdown_pct, sharpe_ratio, sortino_ratio,
 * win_rate_pct, total_trades, equity_curve, drawdown_curve, notes) plus the
 * paper-book extensions an adapter must supply (cash, paper_fills,
 * positions, symbols). The portfolio payload follows digiquant-web's
 * DashboardTearsheetView content model: a performance KPI row, per-book
 * holdings/strategy table, combined risk matrix, allocation, and an
 * "Alerts & health" box.
 *
 * Every figure that leaves this module has passed the honesty contract in
 * ./stats (port of digiquant.stats.honesty + the mirror-bot row floors):
 * ratio-class metrics need 30 equity rows, return/drawdown need 2, a paper
 * fill has no per-trade PnL so the win rate is an em dash plus the fill
 * count, and a counted win rate is REFUSED below n=10 and otherwise carries
 * its Wilson 95% CI. Builders are pure — all formatting decisions are
 * testable without React.
 */
import {
  countedWinRate,
  MIN_RATIO_ROWS,
  MIN_RETURN_ROWS,
  paperWinRate,
  ratioFromRows,
  returnFromRows,
} from "./stats";
import type { StrategySheetPoint } from "./strategy-sheet-model";

/* --------------------------------------------------------------------------
 * Payload (input) shapes
 * ------------------------------------------------------------------------ */

/** One paper fill — an execution with no per-trade PnL. */
export interface PaperFill {
  /** Execution time (UTC), preformatted. */
  t: string;
  symbol: string;
  side: "buy" | "sell";
  size: number;
  price: number;
  fee: number;
}

/** One book's tearsheet payload — TearsheetData 1.4 keys + paper extensions. */
export interface TearsheetDocumentStrategy {
  strategy: string;
  symbol: string;
  /** Display title; defaults to the strategy id. */
  label?: string | null;
  /** Short column label for the combined risk matrix (e.g. "RSPS"). */
  short?: string | null;
  schema_version?: string;
  generated_at?: string;
  period_start?: string | null;
  period_end?: string | null;
  engine?: string | null;
  /** "paper" — paper fills carry no per-trade PnL, so the win rate refuses. */
  mode?: string;
  initial_capital: number;
  final_equity: number;
  cash: number;
  /** Traded universe symbols (the page subtitle lists them). */
  symbols?: string[];
  equity_curve: { t: string; v: number }[];
  drawdown_curve?: { t: string; v: number }[];
  net_profit_pct?: number | null;
  max_drawdown_pct?: number | null;
  volatility_pct?: number | null;
  sharpe_ratio?: number | null;
  sortino_ratio?: number | null;
  calmar_ratio?: number | null;
  profit_factor?: number | null;
  win_rate_pct?: number | null;
  total_trades: number;
  /** Counted wins of closed round trips — only a non-paper population sets this. */
  wins?: number | null;
  paper_fills?: PaperFill[];
  positions?: { legs: number; gross_usd: number } | null;
  notes?: string[];
}

/** One book row of the portfolio page (per-book series + table facts). */
export interface PortfolioBook {
  id: string;
  short: string;
  equity_start: number;
  equity: number;
  return_pct: number | null;
  max_drawdown_pct: number | null;
  gross_usd: number;
  legs: number;
  trades: number;
  /** "traded" | "flat" … */
  status: string;
  points: { t: string; v: number }[];
}

/** Portfolio-level payload — the DashboardTearsheetView content model. */
export interface TearsheetDocumentPortfolio {
  title: string;
  subtitle: string;
  badge: string;
  /** Combined seed — sum of the books' equity_start. */
  initial_capital: number;
  /** Combined book value at the close. */
  final_equity: number;
  /** Combined day change (%); null = flat / unknown. */
  day_pct: number | null;
  gross_exposure_usd: number;
  volatility_pct?: number | null;
  sharpe_ratio?: number | null;
  sortino_ratio?: number | null;
  max_drawdown_pct?: number | null;
  books: PortfolioBook[];
  allocation: { cash_pct: number; deployed_pct: number; note: string };
  health: { mode: string; network: string; ticks: number; failures: number; image: string };
  /** Batched-alerts line ("none" or a count/list) for the Alerts & health box. */
  alerts_batched: string;
  events?: {
    ok: number;
    noop: number;
    blocked: number;
    latest_ts: string;
    latest_status: string;
    latest_detail: string;
  } | null;
  footnote?: string | null;
}

/** The whole document payload — schema 1.4-doc envelope. */
export interface TearsheetDocumentPayload {
  schema_version: string;
  /** Running-header title, e.g. "DIGIQUANT · PAPER UPDATE". */
  title: string;
  /** Close the figures describe, e.g. "2026-11-22 close". */
  as_of: string;
  /** Running-header right line, e.g. "PAPER MODE · NO LIVE CAPITAL". */
  mode_line: string;
  generated_at: string;
  provenance: string;
  portfolio: TearsheetDocumentPortfolio;
  strategies: TearsheetDocumentStrategy[];
}

/* --------------------------------------------------------------------------
 * Render (output) shapes — components consume these, never the payload.
 * ------------------------------------------------------------------------ */

export type DocumentTone = "pos" | "neg" | undefined;

export interface DocumentKpi {
  label: string;
  value: string;
  sub?: string;
  tone?: DocumentTone;
}

export interface DocumentTableRow {
  cells: string[];
  /**
   * Cell-level tone, index-aligned with `cells`. Data colour belongs to the
   * signed value in a cell (a return, a drawdown, a P&L) — never to the whole
   * row: equity, gross, legs, trades and status are categorical/neutral and
   * stay ink. `tone` below is the one exception, for rows that ARE a single
   * signed value (the trade log's P&L cell).
   */
  cellTones?: DocumentTone[];
  tone?: DocumentTone;
}

export interface DocumentTableSpec {
  columns: string[];
  rows: DocumentTableRow[];
  foot?: string;
}

export interface DocumentChartSeries {
  points: StrategySheetPoint[];
  baseline: number | null;
  baselineLabel: string | null;
  /**
   * Explicit y-domain [lo, hi]. Equity charts pin a window seeded on
   * equity_start (± max(0.75% of start, 2.5× the data span)) so a paper
   * book's −0.3% week draws as the near-flat line it is instead of a
   * full-height ramp, and the dashed start reference sits mid-plot where
   * it is visible. Null ⇒ the chart's own data domain.
   */
  domain: [number, number] | null;
}

export interface DocumentSeriesRef {
  id: string;
  label: string;
  points: StrategySheetPoint[];
  /** CSS custom property / color string for the stroke + legend swatch. */
  swatch: string;
}

export interface DocumentRiskCell {
  text: string;
  na: boolean;
  tone?: DocumentTone;
}

export interface DocumentRiskMatrix {
  columns: string[];
  rows: { metric: string; cells: DocumentRiskCell[] }[];
}

export interface PortfolioPageModel {
  kind: "portfolio";
  key: string;
  ariaLabel: string;
  title: string;
  subtitle: string;
  badge: string;
  kpis: DocumentKpi[];
  combinedEquity: DocumentChartSeries | null;
  bookRelatives: DocumentSeriesRef[];
  strategyTable: DocumentTableSpec;
  riskMatrix: DocumentRiskMatrix;
  allocation: { cashPct: number; deployedPct: number; barPct: number; note: string };
  healthRows: { label: string; value: string }[];
  events: string | null;
  footnote: string;
}

export interface StrategyDocumentPageModel {
  kind: "strategy";
  key: string;
  ariaLabel: string;
  title: string;
  subtitle: string;
  badge: string;
  kpis: DocumentKpi[];
  riskLine: { label: string; text: string }[];
  insufficient: string | null;
  equity: DocumentChartSeries | null;
  drawdown: DocumentChartSeries | null;
  positions: { legs: number; grossUsd: number };
  fills: DocumentTableSpec | null;
  footnote: string;
}

export type TearsheetDocumentPageModel = PortfolioPageModel | StrategyDocumentPageModel;

export interface TearsheetDocumentModel {
  title: string;
  asOf: string;
  runHeadRight: string;
  generatedAt: string;
  provenance: string;
  pages: TearsheetDocumentPageModel[];
}

/* --------------------------------------------------------------------------
 * Formatting helpers (mono-numeral figures; signs carry direction)
 * ------------------------------------------------------------------------ */

const DASH = "—";

function fmtUsd(v: number, dp = 2): string {
  return v.toLocaleString("en-US", { minimumFractionDigits: dp, maximumFractionDigits: dp });
}

function fmtSignedUsd(v: number): string {
  return (v < 0 ? "-" : "+") + fmtUsd(Math.abs(v));
}

function fmtPctSigned(v: number | null, dp = 2): string {
  if (v === null) return DASH;
  const sign = v < 0 ? "-" : "+";
  return `${sign}${Math.abs(v * 100).toFixed(dp)}%`;
}

function toneOf(v: number | null): DocumentTone {
  if (v === null || v === 0) return undefined;
  return v > 0 ? "pos" : "neg";
}

function finitePoints(curve: { t: string; v: number }[] | undefined): StrategySheetPoint[] {
  if (!Array.isArray(curve)) return [];
  const out: StrategySheetPoint[] = [];
  for (const p of curve) {
    if (p && typeof p.t === "string" && typeof p.v === "number" && Number.isFinite(p.v)) {
      out.push({ t: p.t, v: p.v });
    }
  }
  return out;
}

function kpi(label: string, value: string, opts: { sub?: string; tone?: DocumentTone } = {}): DocumentKpi {
  return { label, value, sub: opts.sub, tone: opts.tone };
}

/** Drawdown vs running peak seeded with `start` (fractions, ≤ 0). */
export function drawdownFromEquity(points: StrategySheetPoint[], start: number): StrategySheetPoint[] {
  let peak = start;
  const out: StrategySheetPoint[] = [];
  for (const p of points) {
    if (p.v > peak) peak = p.v;
    out.push({ t: p.t, v: p.v / peak - 1 });
  }
  return out;
}

/**
 * Y-domain for an equity chart seeded on `start`: ± max(0.75% of start,
 * 2.5× the data span). A tiny paper move (−0.06%) then occupies a few
 * percent of the plot height — essentially flat, never a full-height ramp —
 * while a real trend still uses its natural span. Null when the seed is
 * unusable (the chart falls back to its data domain).
 */
export function equityDomain(
  points: StrategySheetPoint[],
  start: number,
): [number, number] | null {
  if (points.length < 2 || !(start > 0)) return null;
  let min = points[0].v;
  let max = points[0].v;
  for (const p of points) {
    if (p.v < min) min = p.v;
    if (p.v > max) max = p.v;
  }
  const pad = Math.max(0.0075 * start, 2.5 * (max - min));
  return [start - pad, start + pad];
}

/**
 * Chart box geometry for the static print render, [widthPx, heightPx] at
 * CSS 96dpi. MUST move with tearsheet-document.css/.tearsheet-document-tokens.css:
 * page body 182mm, .td-charts grid 1.55fr/1fr with 2.6mm gap (--td-s4),
 * .td-panel padding 1.4mm (--td-s2) each side, .td-chart height 46mm.
 * Derived: wide box 401.6×173.9 → viewBox 439×190; narrow box 255.3×173.9
 * → viewBox 280×190 (useChartLayout floors vbW at 280). Passed to the
 * charts' staticBox so a JS-free render scales glyphs uniformly
 * (preserveAspectRatio="none" needs the true box aspect — see charts.tsx
 * useChartLayout).
 */
export const PRINT_CHART_BOX = {
  wide: [401.6, 173.9] as [number, number],
  narrow: [255.3, 173.9] as [number, number],
};

/**
 * Equity y-axis label: 2-decimal thousands so adjacent ticks over a
 * ±0.75% window differ ("$26.05K" / "$26.15K" / "$26.25K"), unlike
 * fmtCompact which collapses a paper book's whole domain to "$26K"×4.
 */
export function fmtAxisUsd(v: number): string {
  if (Math.abs(v) >= 1000) return `$${(v / 1000).toFixed(2)}K`;
  return `$${v.toFixed(0)}`;
}

/* --------------------------------------------------------------------------
 * Strategy page builder
 * ------------------------------------------------------------------------ */

/** One strategy document page from a book payload. All gates applied here. */
export function buildStrategyDocumentPage(s: TearsheetDocumentStrategy): StrategyDocumentPageModel {
  const points = finitePoints(s.equity_curve);
  const rows = points.length;
  const start = s.initial_capital;
  const last = points.length > 0 ? points[points.length - 1].v : s.final_equity;

  // Honesty gates: return/drawdown need 2 rows, ratios need 30.
  const impliedReturn = start > 0 && rows >= MIN_RETURN_ROWS ? last / start - 1 : null;
  const retPct = returnFromRows(rows, s.net_profit_pct ?? impliedReturn);
  const ddPct = returnFromRows(rows, s.max_drawdown_pct ?? null);
  const volPct = ratioFromRows(rows, s.volatility_pct ?? null);
  const sharpe = ratioFromRows(rows, s.sharpe_ratio ?? null);
  const sortino = ratioFromRows(rows, s.sortino_ratio ?? null);

  const prev = rows >= 2 ? points[rows - 2].v : null;
  const dayPct = prev !== null && prev > 0 ? last / prev - 1 : null;

  const isPaper = (s.mode ?? "paper") === "paper";
  const winRate = isPaper
    ? paperWinRate(s.total_trades)
    : { value: countedWinRate(s.wins ?? 0, s.total_trades), note: "closed round trips" };

  const kpis: DocumentKpi[] = [
    kpi("Equity", `$${fmtUsd(last)}`, { sub: `start $${fmtUsd(start)}` }),
    kpi("Return since start", fmtPctSigned(retPct), {
      sub: retPct === null ? undefined : `${fmtSignedUsd(last - start)} USD`,
      tone: toneOf(retPct),
    }),
    kpi("Day change", fmtPctSigned(dayPct), {
      sub: dayPct === null || prev === null ? undefined : `${fmtSignedUsd(last - prev)} USD`,
    }),
    kpi("Max drawdown", fmtPctSigned(ddPct), { tone: "neg" }),
    kpi("Trades", String(Math.trunc(s.total_trades)), { sub: isPaper ? "paper fills" : undefined }),
    kpi("Win rate", winRate.value, { sub: winRate.note }),
  ];

  const riskLine = [
    { label: "Volatility", text: volPct === null ? DASH : `${(volPct).toFixed(2)}%` },
    { label: "Sharpe", text: sharpe === null ? DASH : sharpe.toFixed(2) },
    { label: "Sortino", text: sortino === null ? DASH : sortino.toFixed(2) },
  ];
  const insufficient = rows < MIN_RATIO_ROWS ? `insufficient history: ${rows} of ${MIN_RATIO_ROWS} rows` : null;

  const equity =
    rows >= 2
      ? {
          points,
          baseline: start > 0 ? start : null,
          baselineLabel: start > 0 ? `start $${fmtUsd(start)}` : null,
          domain: equityDomain(points, start),
        }
      : null;

  const ddPoints =
    finitePoints(s.drawdown_curve).length >= 2
      ? finitePoints(s.drawdown_curve)
      : points.length >= 2
        ? drawdownFromEquity(points, start)
        : [];
  const drawdown =
    ddPoints.length >= 2 ? { points: ddPoints, baseline: 0, baselineLabel: null, domain: null } : null;

  const positions = s.positions ?? { legs: 0, gross_usd: 0 };

  const fillsRows: DocumentTableRow[] = (s.paper_fills ?? []).map((f) => ({
    cells: [
      f.t,
      f.symbol,
      f.side.toUpperCase(),
      String(f.size),
      String(f.price),
      f.fee.toFixed(4),
    ],
    tone: f.side === "buy" ? "pos" : "neg",
  }));
  const totalFee = (s.paper_fills ?? []).reduce((a, f) => a + f.fee, 0);
  const fills: DocumentTableSpec | null =
    fillsRows.length > 0
      ? {
          columns: ["Time (UTC)", "Symbol", "Side", "Size", "Price", "Fee $"],
          rows: fillsRows,
          foot: `net of fees — total fees ${totalFee.toFixed(4)} USD · ${fillsRows.length} fills`,
        }
      : null;

  const symbols = s.symbols ?? [];
  const subtitle =
    `${symbols.length} symbol${symbols.length === 1 ? "" : "s"}: ${symbols.join(" ")}` +
    ` · cash $${fmtUsd(s.cash)} · positions ${positions.legs} leg${positions.legs === 1 ? "" : "s"}`;

  const footnote =
    `${rows} equity row${rows === 1 ? "" : "s"}` +
    (points.length > 0 ? ` (${points[0].t}…${points[points.length - 1].t})` : "") +
    " · return & drawdown need 2 rows (seeded with equity_start)" +
    ` · volatility / Sharpe / Sortino need ${MIN_RATIO_ROWS} rows` +
    " · win rate needs per-trade pnl — paper fills have none";

  return {
    kind: "strategy",
    key: s.strategy,
    ariaLabel: `${s.label ?? s.strategy} strategy page`,
    title: s.label ?? s.strategy,
    subtitle,
    badge: (s.mode ?? "paper").toUpperCase(),
    kpis,
    riskLine,
    insufficient,
    equity,
    drawdown,
    positions: { legs: positions.legs, grossUsd: positions.gross_usd },
    fills,
    footnote,
  };
}

/* --------------------------------------------------------------------------
 * Portfolio page builder
 * ------------------------------------------------------------------------ */

function combinedSeries(books: PortfolioBook[]): StrategySheetPoint[] {
  if (books.length === 0) return [];
  const byDate = new Map<string, number>();
  for (const b of books) {
    for (const p of finitePoints(b.points)) {
      byDate.set(p.t, (byDate.get(p.t) ?? 0) + p.v);
    }
  }
  return [...byDate.entries()].map(([t, v]) => ({ t, v }));
}

/** The portfolio page — combined view + per-book rows, all gates applied. */
export function buildPortfolioPage(p: TearsheetDocumentPortfolio): PortfolioPageModel {
  const combined = combinedSeries(p.books);
  const rows = combined.length;
  const start = p.initial_capital;
  const bookValue = p.final_equity;

  const retPct = returnFromRows(rows, start > 0 && rows >= MIN_RETURN_ROWS ? bookValue / start - 1 : null);
  const dayPct = returnFromRows(rows, p.day_pct);
  const dayUsd = rows >= 2 ? combined[rows - 1].v - combined[rows - 2].v : null;
  const ddPct = returnFromRows(rows, p.max_drawdown_pct ?? null);
  const volPct = ratioFromRows(rows, p.volatility_pct ?? null);
  const sharpe = ratioFromRows(rows, p.sharpe_ratio ?? null);
  const sortino = ratioFromRows(rows, p.sortino_ratio ?? null);

  const kpis: DocumentKpi[] = [
    kpi("Book value", `$${fmtUsd(bookValue)}`, { sub: `sum of ${p.books.length} books` }),
    kpi("Day", dayUsd === null ? "$0.00" : fmtSignedUsd(dayUsd), {
      sub: dayPct === null ? "0.00% · flat" : fmtPctSigned(dayPct),
    }),
    kpi("Return since start", fmtPctSigned(retPct), {
      sub: retPct === null ? undefined : `${fmtSignedUsd(bookValue - start)} USD`,
      tone: toneOf(retPct),
    }),
    kpi("Gross exposure", `$${fmtUsd(p.gross_exposure_usd)}`, { sub: "flat · 0 legs" }),
    kpi("Strategies", String(p.books.length), { sub: "paper books" }),
  ];

  const combinedEquity: DocumentChartSeries | null =
    rows >= 2
      ? {
          points: combined,
          baseline: start > 0 ? start : null,
          baselineLabel: start > 0 ? `start $${fmtUsd(start)}` : null,
          domain: equityDomain(combined, start),
        }
      : null;

  const bookRelatives: DocumentSeriesRef[] = p.books.map((b, i) => ({
    id: b.id,
    label: b.short || b.id,
    points: finitePoints(b.points).map((pt) => ({
      t: pt.t,
      v: b.equity_start > 0 ? (pt.v / b.equity_start - 1) * 100 : 0,
    })),
    swatch: `var(--td-series-${Math.min(i + 1, 4)})`,
  }));

  const strategyTable: DocumentTableSpec = {
    columns: ["Strategy", "Equity USD", "Return", "Max DD", "Gross", "Legs", "Trades", "Status"],
    rows: p.books.map((b) => {
      const ret = returnFromRows(finitePoints(b.points).length, b.return_pct);
      const dd = returnFromRows(finitePoints(b.points).length, b.max_drawdown_pct);
      return {
        cells: [
          b.id,
          `$${fmtUsd(b.equity)}`,
          fmtPctSigned(ret),
          fmtPctSigned(dd),
          `$${fmtUsd(b.gross_usd)}`,
          String(b.legs),
          String(b.trades),
          b.status,
        ],
        // Only the two signed figures carry a data colour. Equity is a level,
        // gross/legs/trades/status are categorical: painting them with the
        // row's return tone was the leak the vision pass caught.
        cellTones: [
          undefined,
          undefined,
          ret !== null && ret < 0 ? "neg" : undefined,
          dd !== null && dd < 0 ? "neg" : undefined,
          undefined,
          undefined,
          undefined,
          undefined,
        ],
      };
    }),
  };

  const naCell = (tone?: DocumentTone): DocumentRiskCell => ({ text: DASH, na: true, tone });
  const pctCell = (v: number | null): DocumentRiskCell => ({
    text: fmtPctSigned(v),
    na: v === null,
    tone: toneOf(v),
  });
  const textCell = (v: number | null, dp: number): DocumentRiskCell => ({
    text: v === null ? DASH : v.toFixed(dp),
    na: v === null,
  });

  const riskMatrix: DocumentRiskMatrix = {
    columns: ["Combined", ...p.books.map((b) => b.short || b.id)],
    rows: [
      {
        metric: "Volatility (ann.)",
        cells: [
          textCell(volPct, 2),
          ...p.books.map(() => naCell()),
        ],
      },
      {
        metric: "Sharpe",
        cells: [textCell(sharpe, 2), ...p.books.map(() => naCell())],
      },
      {
        metric: "Sortino",
        cells: [textCell(sortino, 2), ...p.books.map(() => naCell())],
      },
      {
        metric: "Max drawdown",
        cells: [
          pctCell(ddPct),
          ...p.books.map((b) =>
            pctCell(returnFromRows(finitePoints(b.points).length, b.max_drawdown_pct)),
          ),
        ],
      },
      {
        metric: "Win rate",
        cells: [naCell(), ...p.books.map(() => naCell())],
      },
    ],
  };

  const healthRows = [
    { label: "runner", value: `${p.health.mode} · ${p.health.network}` },
    { label: "ticks / failures", value: `${p.health.ticks} / ${p.health.failures}` },
    { label: "image", value: p.health.image },
    { label: "alerts batched since last update", value: p.alerts_batched },
  ];

  const events = p.events
    ? `runner events · plan:ok ${p.events.ok} · plan:noop ${p.events.noop} · plan:blocked ${p.events.blocked}` +
      ` — latest ${p.events.latest_ts} ${p.events.latest_status} (${p.events.latest_detail})`
    : null;

  const footnote =
    p.footnote ??
    (`combined = sum of ${p.books.length} books · return & drawdown seeded with combined equity_start ($${fmtUsd(start)})` +
      ` · volatility / Sharpe / Sortino need ${MIN_RATIO_ROWS} equity rows (${rows} present)` +
      " · win rate needs per-trade pnl — shown as —, never estimated");

  return {
    kind: "portfolio",
    key: "portfolio",
    ariaLabel: "Portfolio page",
    title: p.title,
    subtitle: p.subtitle,
    badge: p.badge,
    kpis,
    combinedEquity,
    bookRelatives,
    strategyTable,
    riskMatrix,
    allocation: {
      cashPct: p.allocation.cash_pct,
      deployedPct: p.allocation.deployed_pct,
      barPct: p.allocation.deployed_pct,
      note: p.allocation.note,
    },
    healthRows,
    events,
    footnote,
  };
}

/* --------------------------------------------------------------------------
 * Document builder — PAGE ORDER: portfolio first, then per-strategy pages.
 * ------------------------------------------------------------------------ */

/** Build the full document model from a payload. */
export function buildTearsheetDocument(payload: TearsheetDocumentPayload): TearsheetDocumentModel {
  return {
    title: payload.title,
    asOf: payload.as_of,
    runHeadRight: payload.mode_line,
    generatedAt: payload.generated_at,
    provenance: payload.provenance,
    pages: [
      buildPortfolioPage(payload.portfolio),
      ...payload.strategies.map(buildStrategyDocumentPage),
    ],
  };
}
