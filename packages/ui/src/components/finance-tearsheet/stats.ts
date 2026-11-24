/**
 * Derived statistics + the statistical-honesty contract of the tearsheet
 * print path (#1463 + the 2026-11-23 digiquant paper-update L1).
 *
 * The first two helpers are verbatim from
 * apps/digiquant-web/components/tearsheet/stats.ts (#1463); the full
 * derived-stats library (CAGR, Sharpe/Sortino/Omega, annual rows …) is
 * app-owned data wiring and stays with the consumers.
 *
 * The honesty block ports digiquant.stats.honesty (Python, MIT-ported from
 * LuxAlgo edge-stats; warn 30 / refuse 10) and mirror-bot's MIN_RETURN_ROWS /
 * MIN_RATIO_ROWS floors so the TS print path enforces the same rules the
 * Python engine enforces: ratios need 30 equity rows, return/drawdown need
 * 2, a win rate never renders without its sample size (Wilson 95% CI), is
 * REFUSED below n=10, and a paper fill has no per-trade PnL so a paper
 * book's win rate is an em dash plus the fill count. No bare percentages
 * leave this module.
 */

/** Daily simple returns from a mark-to-market equity curve. */
export function dailyReturnsFromEquity(points: { v: number }[]): number[] {
  const rets: number[] = [];
  for (let i = 1; i < points.length; i++) {
    const prev = points[i - 1].v;
    if (prev > 0) rets.push(points[i].v / prev - 1);
  }
  return rets;
}

function mean(xs: number[]): number {
  return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0;
}

function sampleStd(xs: number[]): number {
  if (xs.length < 2) return 0;
  const m = mean(xs);
  const v = xs.reduce((a, x) => a + (x - m) ** 2, 0) / (xs.length - 1);
  return Math.sqrt(v);
}

const TRADING_DAYS = 252;

/** Annualized volatility (%) from daily returns. */
export function annualizedVolPct(returns: number[]): number | null {
  if (returns.length < 2) return null;
  return sampleStd(returns) * Math.sqrt(TRADING_DAYS) * 100;
}

/* ==========================================================================
   Honesty contract — ported from digiquant.stats.honesty (Wilson 95%,
   warn 30 / refuse 10) + mirror-bot tearsheet.ts row floors.
   ========================================================================== */

/** z for a 95% two-sided score interval. */
export const Z_95 = 1.959963984540054;

/** A counted sample below this warns (LOW SAMPLE) but still publishes. */
export const WARN_FLOOR = 30;

/** A counted sample below this is REFUSED — no number, no interval. */
export const REFUSE_FLOOR = 10;

/** Volatility / Sharpe / Sortino-class ratios need this many equity rows. */
export const MIN_RATIO_ROWS = 30;

/** Return and drawdown need this many equity rows. */
export const MIN_RETURN_ROWS = 2;

export interface WilsonInterval {
  /** Point estimate — k / n. */
  estimate: number;
  lo: number;
  hi: number;
}

/**
 * Wilson score interval for a binomial proportion (default 95%).
 * Null when n <= 0; throws on impossible counts (k < 0 or k > n) so a bad
 * payload fails loudly instead of rendering a plausible interval.
 */
export function wilsonInterval(k: number, n: number, z: number = Z_95): WilsonInterval | null {
  if (n <= 0) return null;
  if (k < 0 || k > n) throw new Error(`impossible counts: k=${k} n=${n}`);
  const p = k / n;
  const z2 = z * z;
  const denom = 1 + z2 / n;
  const center = (p + z2 / (2 * n)) / denom;
  const half = (z * Math.sqrt((p * (1 - p)) / n + z2 / (4 * n * n))) / denom;
  return { estimate: p, lo: Math.max(0, center - half), hi: Math.min(1, center + half) };
}

/**
 * Render "{pct}% (k/n, n=N, 95% CI [lo, hi])" — never a bare percentage.
 * REFUSED below the refuse floor; "— LOW SAMPLE (n < 30)" appended below the
 * warn floor. Verbatim port of format_honest_rate.
 */
export function formatHonestRate(
  k: number,
  n: number,
  opts: { warn?: number; refuse?: number } = {},
): string {
  const warn = opts.warn ?? WARN_FLOOR;
  const refuse = opts.refuse ?? REFUSE_FLOOR;
  if (n < refuse) return `REFUSED — n < ${refuse} (n=${n})`;
  const w = wilsonInterval(k, n);
  if (w === null) return `REFUSED — n < ${refuse} (n=${n})`;
  let s = `${(w.estimate * 100).toFixed(1)}% (${k}/${n}, n=${n}, 95% CI [${(w.lo * 100).toFixed(1)}%, ${(
    w.hi * 100
  ).toFixed(1)}%])`;
  if (n < warn) s += ` — LOW SAMPLE (n < ${warn})`;
  return s;
}

/** A ratio-class figure publishes only with MIN_RATIO_ROWS equity rows. */
export function ratioFromRows(rows: number, value: number | null): number | null {
  if (rows < MIN_RATIO_ROWS || value === null || !Number.isFinite(value)) return null;
  return value;
}

/** A return / drawdown figure publishes only with MIN_RETURN_ROWS rows. */
export function returnFromRows(rows: number, value: number | null): number | null {
  if (rows < MIN_RETURN_ROWS || value === null || !Number.isFinite(value)) return null;
  return value;
}

/** Win rate for paper fills: an em dash plus the fill count — a fill has no PnL. */
export function paperWinRate(totalFills: number): { value: string; note: string } {
  return { value: "—", note: `${totalFills} paper fills · no per-trade pnl` };
}

/**
 * Win rate for a counted population (k wins in n closed trips): REFUSED
 * below the refuse floor, otherwise the honest rate with its Wilson CI.
 */
export function countedWinRate(k: number, n: number): string {
  return formatHonestRate(k, n);
}
