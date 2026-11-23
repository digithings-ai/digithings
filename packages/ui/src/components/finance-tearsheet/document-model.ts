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
  /**
   * Execution fee in USD, or null when the payload does not carry one
   * (TearsheetData 1.4 trade records have no fee field). Null renders as an
   * em dash, never as a zero.
   */
  fee: number | null;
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
  /** Unmarked cash; null when the payload does not carry it (renders as —). */
  cash: number | null;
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
  /**
   * Open exposure, or null/absent when the payload carries no position marks.
   * The paper adapter never computes it (sizes without marks), so absence is
   * the normal case and renders as an em dash — never a measured zero.
   */
  positions?: { legs: number | null; gross_usd: number | null } | null;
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
  /** Null when no measured gross exposure is reported (renders "—"). */
  gross_usd: number | null;
  /** Null when no leg count is reported (renders "—"). */
  legs: number | null;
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
  /** Measured combined gross exposure, or null when the payload reports none. */
  gross_exposure_usd: number | null;
  volatility_pct?: number | null;
  sharpe_ratio?: number | null;
  sortino_ratio?: number | null;
  max_drawdown_pct?: number | null;
  books: PortfolioBook[];
  /**
   * Allocation split, or nulls when the payload does not record one — the
   * paper adapter omits the block when the store holds no sizing policy.
   * Null never becomes a made-up 100/0 bar.
   */
  allocation: { cash_pct: number | null; deployed_pct: number | null; note: string };
  /**
   * Runner health. `ticks`/`failures` are null when the payload does not
   * report them (the paper adapter reads a snapshot, not the runner).
   */
  health: { mode: string; network: string; ticks: number | null; failures: number | null; image: string };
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
  allocation: {
    cashPct: number | null;
    deployedPct: number | null;
    barPct: number | null;
    note: string;
  };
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
  /** Null when the payload reports no position marks / leg count ("—"). */
  positions: { legs: number | null; grossUsd: number | null } | null;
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

/**
 * A money figure, or the em dash when the payload carries no number. Hand-built
 * payloads may omit the key entirely rather than set it to null; both mean
 * "not reported" and neither may reach `toLocaleString`.
 */
function fmtMoneyOrDash(v: number | null | undefined, dp = 2): string {
  return typeof v === "number" && Number.isFinite(v) ? `$${fmtUsd(v, dp)}` : DASH;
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

  // No position marks in the payload ⇒ no exposure is asserted. The em dash is
  // the same suppression the ratio floors use; a measured 0 only appears when
  // the payload actually reports one.
  const positions = s.positions ?? null;
  const legs = positions?.legs ?? null;
  const grossUsd = positions?.gross_usd ?? null;

  const fillsRows: DocumentTableRow[] = (s.paper_fills ?? []).map((f) => ({
    cells: [
      f.t,
      f.symbol,
      f.side.toUpperCase(),
      String(f.size),
      String(f.price),
      f.fee === null ? DASH : f.fee.toFixed(4),
    ],
    tone: f.side === "buy" ? "pos" : "neg",
  }));
  const knownFees = (s.paper_fills ?? []).filter(
    (f): f is PaperFill & { fee: number } => typeof f.fee === "number",
  );
  const totalFee = knownFees.reduce((a, f) => a + f.fee, 0);
  const allFeesKnown = knownFees.length === (s.paper_fills ?? []).length;
  const fills: DocumentTableSpec | null =
    fillsRows.length > 0
      ? {
          columns: ["Time (UTC)", "Symbol", "Side", "Size", "Price", "Fee $"],
          rows: fillsRows,
          foot:
            (allFeesKnown
              ? `net of fees — total fees ${totalFee.toFixed(4)} USD`
              : "fees not carried by the payload — shown as —") +
            ` · ${fillsRows.length} fills`,
        }
      : null;

  const symbols = s.symbols ?? [];
  const cashText = s.cash === null || s.cash === undefined ? DASH : `$${fmtUsd(s.cash)}`;
  const legsText = legs === null ? DASH : `${legs} leg${legs === 1 ? "" : "s"}`;
  const subtitle =
    `${symbols.length} symbol${symbols.length === 1 ? "" : "s"}: ${symbols.join(" ")}` +
    ` · cash ${cashText} · positions ${legsText}`;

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
    positions: positions === null ? null : { legs, grossUsd },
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
  // Date-sorted and deterministic: Map insertion order follows whichever book
  // was read first, which is not a series order a chart or a day change may use.
  return [...byDate.entries()]
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([t, v]) => ({ t, v }));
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

  // Exposure is measured data or nothing. A single book without a reported leg
  // count makes the combined count unknown too — never a zero.
  const totalLegs =
    p.books.length === 0 || p.books.some((b) => typeof b.legs !== "number")
      ? null
      : p.books.reduce((a, b) => a + (b.legs as number), 0);

  const kpis: DocumentKpi[] = [
    kpi("Book value", `$${fmtUsd(bookValue)}`, { sub: `sum of ${p.books.length} books` }),
    kpi("Day", dayUsd === null ? DASH : fmtSignedUsd(dayUsd), {
      sub: dayPct === null ? DASH : fmtPctSigned(dayPct),
    }),
    kpi("Return since start", fmtPctSigned(retPct), {
      sub: retPct === null ? undefined : `${fmtSignedUsd(bookValue - start)} USD`,
      tone: toneOf(retPct),
    }),
    kpi("Gross exposure", fmtMoneyOrDash(p.gross_exposure_usd), {
      sub: totalLegs === null ? DASH : `${totalLegs} leg${totalLegs === 1 ? "" : "s"}`,
    }),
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
          b.gross_usd === null || b.gross_usd === undefined ? DASH : `$${fmtUsd(b.gross_usd)}`,
          typeof b.legs === "number" ? String(b.legs) : DASH,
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
    {
      label: "ticks / failures",
      value:
        p.health.ticks === null || p.health.failures === null
          ? DASH
          : `${p.health.ticks} / ${p.health.failures}`,
    },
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
 * Bridge: digiquant paper adapter (TearsheetData 1.4) → document payload
 * ------------------------------------------------------------------------ */

/**
 * One metric as the adapter emits it: value, availability, and why it is
 * missing. The unit is the metric's own — percentage points for `*_pct`,
 * a raw ratio for Sharpe/Sortino/Calmar/profit factor, USD for money.
 */
export interface PaperMetricEnvelope {
  value: number | null;
  available: boolean;
  reason: string | null;
  detail: string;
  n: number | null;
  need: number | null;
  coverage?: { start: string; end: string; rows: number } | null;
}

/** One `TearsheetData` trade record — for the adapter, always a paper fill. */
export interface PaperTradeRecord {
  n: number;
  direction: string;
  entry_label: string;
  entry_date: string;
  entry_price: number;
  qty: number;
  exit_reason: string;
  pnl?: number;
}

/** `books/<id>.json` — one book exactly as `from_paper_book` writes it. */
export interface PaperBookJson {
  schema_version?: string;
  strategy: string;
  symbol: string;
  short?: string | null;
  engine?: string | null;
  mode?: string | null;
  generated_at?: string;
  data_source?: string;
  period_start?: string;
  period_end?: string;
  initial_capital: number;
  final_equity: number;
  net_profit?: number;
  net_profit_pct?: number | null;
  max_drawdown_pct?: number | null;
  sharpe_ratio?: number | null;
  sortino_ratio?: number | null;
  calmar_ratio?: number | null;
  profit_factor?: number | null;
  win_rate_pct?: number | null;
  total_trades: number;
  equity_curve: { t: string; v: number }[];
  drawdown_curve?: { t: string; v: number }[];
  trades?: PaperTradeRecord[];
  notes?: string[];
  /** Position marks, if a future adapter version computes them. */
  positions?: { legs?: number | null; gross_usd?: number | null } | null;
  current_signal?: { position?: string; entry_label?: string; last_signal_date?: string } | null;
}

/** One `portfolio.json` book row — the adapter's aggregate entry per book. */
export interface PaperPortfolioBook {
  strategy: string;
  symbol: string;
  initial_capital: number;
  final_equity: number;
  net_profit: number;
  net_profit_pct: number | null;
  max_drawdown_pct: number | null;
  total_trades: number;
  fills: number;
  equity_rows: number;
  /** Measured exposure, when a future adapter version reports position marks. */
  gross_usd?: number | null;
  legs?: number | null;
  positions?: { legs?: number | null; gross_usd?: number | null } | null;
  coverage: { start: string; end: string; rows: number };
  metrics: Record<string, PaperMetricEnvelope>;
}

/** `portfolio.json` — `build_paper_portfolio`'s artifact. */
export interface PaperPortfolioJson {
  schema_version: string;
  artifact: string;
  mode: string;
  generated_at: string;
  data_source: string;
  books: PaperPortfolioBook[];
  portfolio: {
    book_count: number;
    initial_capital: number;
    final_equity: number;
    aggregate_basis: string;
    coverage: { start: string; end: string; rows: number };
    equity_curve: { t: string; v: number }[];
    metrics: Record<string, PaperMetricEnvelope>;
    /** Measured combined exposure, when a future adapter version reports it. */
    gross_exposure_usd?: number | null;
  };
  warnings: string[];
  allocation?: { policy: string; source_key: string; record?: unknown } | null;
}

/** The adapter's whole output directory: `portfolio.json` + one JSON per book. */
export interface PaperTearsheetBundle {
  portfolio: PaperPortfolioJson;
  books: PaperBookJson[];
}

const _num = (v: unknown): number | null =>
  typeof v === "number" && Number.isFinite(v) ? v : null;

/** Percentage points → fraction; the document model's unit for returns. */
const _pctPointsToFraction = (v: unknown): number | null => {
  const n = _num(v);
  return n === null ? null : n / 100;
};

/** An envelope's value, or null when the adapter says it is unavailable. */
const _envelopeValue = (m: PaperMetricEnvelope | undefined): number | null =>
  m && m.available ? _num(m.value) : null;

/** Short column label for the risk matrix: the adapter's `short`, else symbol, else id tail. */
function paperShortLabel(strategy: string, symbol?: string | null, short?: string | null): string {
  if (short && short.trim()) return short.trim();
  const sym = (symbol ?? "").trim();
  if (sym && sym !== "MULTI") return sym;
  const tail = strategy.split(/[-_]/).filter(Boolean).pop() ?? strategy;
  return tail.toUpperCase();
}

/**
 * Days every book reports — the adapter's `common_days_all_books` basis. An
 * empty curve on any book makes the basis empty, exactly as the Python
 * aggregate does (no forward fill, no partial sums).
 */
function commonDays(curves: { t: string }[][]): Set<string> {
  if (curves.length === 0 || curves.some((c) => c.length === 0)) return new Set();
  const sets = curves.map((c) => new Set(c.map((p) => p.t)));
  const [first, ...rest] = sets;
  return new Set([...first].filter((t) => rest.every((s) => s.has(t))));
}

/**
 * Adapt the digiquant paper adapter's emitted artifacts into the document
 * payload this renderer consumes. The adapter's contract is NOT redefined
 * here: every field is mapped, missing values stay missing (null → em dash),
 * and the only arithmetic is the unit conversion the two sides disagree on.
 *
 * Mapping (adapter → document):
 *   books/<id>.json strategy            → strategy / PortfolioBook.id
 *   symbol | short | id tail            → PortfolioBook.short, page title
 *   initial_capital                     → initial_capital, PortfolioBook.equity_start
 *   final_equity                        → final_equity, PortfolioBook.equity
 *   net_profit_pct      (pp)            → net_profit_pct / 100 (fraction)
 *   max_drawdown_pct    (pp)            → max_drawdown_pct / 100 (fraction)
 *   drawdown_curve[].v  (pp)            → drawdown_curve[].v / 100 (fraction)
 *   equity_curve[].v    (USD)           → equity_curve[].v (USD, unchanged)
 *   volatility envelope (pp)            → volatility_pct (pp, unchanged)
 *   sharpe/sortino/calmar/profit_factor → same key (ratio, unchanged)
 *   total_trades                        → total_trades / PortfolioBook.trades
 *   trades[]                            → paper_fills[] (fee: null — not carried)
 *   portfolio.equity_curve (common day) → the combined series' day change
 *   portfolio.metrics                   → portfolio page ratios
 *   warnings[]                          → alerts_batched line
 *   allocation block                    → allocation note; split only if recorded
 *   — (not in the contract)             → health ticks/failures/network: null
 */
export function fromTearsheetData(
  bundle: PaperTearsheetBundle,
  opts: { title?: string; modeLine?: string; asOf?: string } = {},
): TearsheetDocumentPayload {
  const p = bundle.portfolio;
  const byId = new Map(bundle.books.map((b) => [b.strategy, b]));
  const curves = p.books.map((e) => byId.get(e.strategy)?.equity_curve ?? []);
  const common = commonDays(curves);
  const agg = finitePoints(p.portfolio.equity_curve).filter((pt) => common.has(pt.t));
  const dayPct =
    agg.length >= 2 && agg[agg.length - 2].v > 0
      ? agg[agg.length - 1].v / agg[agg.length - 2].v - 1
      : null;

  // Exposure is only ever what the payload reports. The paper adapter computes
  // no marks, so this is normally absent — and absent must stay absent ("—"),
  // never a measured zero, or a non-flat book would claim "0 legs, $0.00".
  const exposureOf = (
    entry: PaperPortfolioBook,
    file: PaperBookJson | undefined,
  ): { legs: number | null; gross_usd: number | null } | null => {
    const source = file?.positions ?? entry.positions ?? null;
    const legs = _num(source?.legs ?? entry.legs);
    const gross = _num(source?.gross_usd ?? entry.gross_usd);
    if (legs === null && gross === null) return null;
    return { legs, gross_usd: gross };
  };

  const books: PortfolioBook[] = p.books.map((entry) => {
    const file = byId.get(entry.strategy);
    const exposure = exposureOf(entry, file);
    return {
      id: entry.strategy,
      short: paperShortLabel(entry.strategy, entry.symbol, file?.short ?? null),
      equity_start: entry.initial_capital,
      equity: entry.final_equity,
      return_pct: _pctPointsToFraction(entry.net_profit_pct ?? file?.net_profit_pct),
      max_drawdown_pct: _pctPointsToFraction(entry.max_drawdown_pct ?? file?.max_drawdown_pct),
      gross_usd: exposure?.gross_usd ?? null,
      legs: exposure?.legs ?? null,
      trades: entry.total_trades,
      status: entry.fills > 0 ? "traded" : "flat",
      points: finitePoints(file?.equity_curve).filter((pt) => common.has(pt.t)),
    };
  });

  const strategies: TearsheetDocumentStrategy[] = p.books.map((entry) => {
    const file = byId.get(entry.strategy);
    const flat = (file?.current_signal?.position ?? "flat") === "flat";
    const trades = file?.trades ?? [];
    const traded = [...new Set(trades.map((t) => t.entry_label).filter(Boolean))];
    const symbol = (file?.symbol ?? entry.symbol ?? "").trim();
    return {
      strategy: entry.strategy,
      symbol,
      label: entry.strategy,
      short: paperShortLabel(entry.strategy, entry.symbol, file?.short ?? null),
      schema_version: file?.schema_version ?? p.schema_version,
      generated_at: file?.generated_at ?? p.generated_at,
      period_start: file?.period_start,
      period_end: file?.period_end,
      engine: file?.engine ?? "paper",
      mode: "paper",
      initial_capital: entry.initial_capital,
      final_equity: entry.final_equity,
      // A flat book's equity is cash (nothing is marked); otherwise the
      // contract carries no cash figure, so it is not asserted.
      cash: flat ? entry.final_equity : null,
      symbols: traded.length > 0 ? traded : symbol && symbol !== "MULTI" ? [symbol] : [],
      equity_curve: finitePoints(file?.equity_curve),
      drawdown_curve: finitePoints(file?.drawdown_curve).map((pt) => ({
        t: pt.t,
        v: _pctPointsToFraction(pt.v) ?? 0,
      })),
      net_profit_pct: _pctPointsToFraction(entry.net_profit_pct ?? file?.net_profit_pct),
      max_drawdown_pct: _pctPointsToFraction(entry.max_drawdown_pct ?? file?.max_drawdown_pct),
      volatility_pct: _envelopeValue(entry.metrics.volatility),
      sharpe_ratio: _envelopeValue(entry.metrics.sharpe) ?? file?.sharpe_ratio ?? null,
      sortino_ratio: _envelopeValue(entry.metrics.sortino) ?? file?.sortino_ratio ?? null,
      calmar_ratio: file?.calmar_ratio ?? null,
      profit_factor: file?.profit_factor ?? null,
      win_rate_pct: _envelopeValue(entry.metrics.win_rate) ?? file?.win_rate_pct ?? null,
      total_trades: entry.total_trades,
      paper_fills: trades.map((t) => ({
        t: t.entry_date,
        symbol: t.entry_label,
        side: t.direction === "short" ? ("sell" as const) : ("buy" as const),
        size: t.qty,
        price: t.entry_price,
        fee: null,
      })),
      positions: exposureOf(entry, file),
      notes: file?.notes ?? [],
    };
  });

  const allocRecord = p.allocation?.record as Record<string, unknown> | undefined;
  const cashPct = _num(allocRecord?.cash_pct);
  const deployedPct = _num(allocRecord?.deployed_pct);
  const allocation = p.allocation
    ? {
        cash_pct: cashPct,
        deployed_pct: deployedPct,
        note:
          `sizing policy from kv.${p.allocation.source_key}: ${p.allocation.policy}` +
          (cashPct === null || deployedPct === null
            ? " — the store records no cash/deployed split, so none is shown"
            : ""),
      }
    : {
        cash_pct: null,
        deployed_pct: null,
        note: "allocation omitted: the store records no runtime sizing policy — no sizing split is asserted",
      };

  const coverage = p.portfolio.coverage;
  const basis =
    p.portfolio.aggregate_basis === "common_days_all_books"
      ? "days every book reports"
      : p.portfolio.aggregate_basis;
  const asOfDate = coverage.end || (p.generated_at || "").slice(0, 10);
  const asOf = opts.asOf ?? (asOfDate ? `${asOfDate} close` : "unknown close");

  return {
    schema_version: "1.4-doc",
    title: opts.title ?? "DIGIQUANT · PAPER UPDATE",
    as_of: asOf,
    mode_line: opts.modeLine ?? "PAPER MODE · NO LIVE CAPITAL",
    generated_at: p.generated_at,
    provenance: `${p.data_source} · TearsheetData ${p.schema_version} via fromTearsheetData`,
    portfolio: {
      title: "Full portfolio",
      subtitle: `${p.books.length} paper book${p.books.length === 1 ? "" : "s"} · combined on ${basis}`,
      badge: (p.mode || "paper").toUpperCase(),
      initial_capital: p.portfolio.initial_capital,
      final_equity: p.portfolio.final_equity,
      day_pct: dayPct,
      // Reported combined exposure wins; otherwise only a complete per-book sum
      // is a measurement. Anything else is unknown, not zero.
      gross_exposure_usd:
        _num(p.portfolio.gross_exposure_usd) ??
        (books.every((b) => b.gross_usd !== null)
          ? books.reduce((a, b) => a + (b.gross_usd ?? 0), 0)
          : null),
      volatility_pct: _envelopeValue(p.portfolio.metrics.volatility),
      sharpe_ratio: _envelopeValue(p.portfolio.metrics.sharpe),
      sortino_ratio: _envelopeValue(p.portfolio.metrics.sortino),
      max_drawdown_pct: _pctPointsToFraction(
        _envelopeValue(p.portfolio.metrics.max_drawdown),
      ),
      books,
      allocation,
      health: {
        mode: p.mode || "paper",
        network: "not reported",
        ticks: null,
        failures: null,
        image: "not reported",
      },
      alerts_batched: p.warnings.length > 0 ? p.warnings.join(" · ") : "none",
      events: null,
      footnote:
        `combined = sum of ${p.books.length} book${p.books.length === 1 ? "" : "s"} on ${basis}` +
        (coverage.start ? ` (${coverage.start}…${coverage.end}, ${coverage.rows} day${coverage.rows === 1 ? "" : "s"})` : "") +
        " · no forward fill" +
        " · return & drawdown need 2 common days; volatility / Sharpe / Sortino need 30" +
        " · win rate needs per-trade pnl — paper fills have none",
    },
    strategies,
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
