import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  buildPortfolioPage,
  buildStrategyDocumentPage,
  buildTearsheetDocument,
  type PortfolioBook,
  type TearsheetDocumentPayload,
  type TearsheetDocumentStrategy,
} from "./document-model";
import { PortfolioPage } from "./PortfolioPage";
import { StrategyDocumentPage } from "./StrategyDocumentPage";
import { TearsheetDocument } from "./TearsheetDocument";

const EQUITY = [
  { t: "2026-11-18", v: 26250.37 },
  { t: "2026-11-19", v: 26248.11 },
  { t: "2026-11-20", v: 26243.9 },
  { t: "2026-11-21", v: 26241.02 },
  { t: "2026-11-22", v: 26237.4 },
];

function strategy(overrides: Partial<TearsheetDocumentStrategy> = {}): TearsheetDocumentStrategy {
  return {
    strategy: "prof-adams-rsps",
    symbol: "RSPS",
    short: "RSPS",
    mode: "paper",
    initial_capital: 26250.37,
    final_equity: 26179.56,
    cash: 26182.73,
    symbols: ["AAPL", "MSFT", "NVDA"],
    equity_curve: EQUITY,
    total_trades: 13,
    paper_fills: [
      { t: "11-20 14:25:01", symbol: "AAPL", side: "buy", size: 10, price: 228.4, fee: 0.018 },
      { t: "11-20 14:25:02", symbol: "NVDA", side: "sell", size: 4, price: 145.2, fee: 0.006 },
    ],
    ...overrides,
  };
}

function payload(): TearsheetDocumentPayload {
  const s = strategy();
  const books: PortfolioBook[] = [
    {
      id: "prof-adams-rsps",
      short: "RSPS",
      equity_start: 26250.37,
      equity: 26237.4,
      return_pct: -0.0049,
      max_drawdown_pct: -0.0049,
      gross_usd: 0,
      legs: 0,
      trades: 13,
      status: "traded",
      points: EQUITY,
    },
  ];
  return {
    schema_version: "1.4-doc",
    title: "DIGIQUANT · PAPER UPDATE",
    as_of: "2026-11-22 close",
    mode_line: "PAPER MODE · NO LIVE CAPITAL",
    generated_at: "2026-11-23 00:27Z",
    provenance: "paper sqlite copy 2026-11-23 00:27Z",
    portfolio: {
      title: "Full portfolio",
      subtitle: "1 paper book · combined view",
      badge: "PAPER",
      initial_capital: 26250.37,
      final_equity: 26237.4,
      day_pct: 0,
      gross_exposure_usd: 0,
      books,
      allocation: { cash_pct: 100, deployed_pct: 0, note: "all books flat" },
      health: { mode: "paper", network: "mainnet", ticks: 2785, failures: 0, image: "candidate-1861768" },
      alerts_batched: "none",
      events: {
        ok: 3,
        noop: 4,
        blocked: 2,
        latest_ts: "2026-11-23 00:18:04",
        latest_status: "plan:noop",
        latest_detail: "no orders",
      },
    },
    strategies: [s],
  };
}

describe("TearsheetDocument (static render)", () => {
  it("renders one A4 page wrapper per page with running header/footer and n/N numbering", () => {
    const html = renderToStaticMarkup(<TearsheetDocument model={buildTearsheetDocument(payload())} />);
    expect(html).toContain('data-tearsheet-document=""');
    const pages = html.split('class="td-page"').length - 1;
    expect(pages).toBe(2);
    expect(html).toContain("page 1 / 2");
    expect(html).toContain("page 2 / 2");
    expect(html).toContain("DIGIQUANT · PAPER UPDATE");
    expect(html).toContain("2026-11-22 close");
    expect(html).toContain("PAPER MODE · NO LIVE CAPITAL");
    expect(html).toContain("generated 2026-11-23 00:27Z");
    expect(html).toContain("paper sqlite copy 2026-11-23 00:27Z");
  });

  it("places the portfolio page before the strategy pages (decided order)", () => {
    const html = renderToStaticMarkup(<TearsheetDocument model={buildTearsheetDocument(payload())} />);
    expect(html.indexOf("Full portfolio")).toBeGreaterThanOrEqual(0);
    expect(html.indexOf("Full portfolio")).toBeLessThan(html.indexOf("prof-adams-rsps"));
    expect(html).toContain('data-portfolio-page=""');
    expect(html).toContain('data-strategy-page=""');
  });
});

describe("PortfolioPage (static render)", () => {
  it("renders the KPI row, strategy table, combined risk matrix and Alerts & health box", () => {
    const html = renderToStaticMarkup(
      <PortfolioPage model={buildPortfolioPage(payload().portfolio)} />,
    );
    expect(html).toContain("Book value");
    expect(html).toContain("$26,237.40");
    expect(html).toContain("Strategy table");
    expect(html).toContain("prof-adams-rsps");
    expect(html).toContain("Risk matrix");
    expect(html).toContain("Metric");
    expect(html).toContain("Combined");
    expect(html).toContain("RSPS");
    expect(html).toContain("Volatility (ann.)");
    expect(html).toContain("Alerts &amp; health");
    expect(html).toContain("alerts batched since last update");
    expect(html).toContain("plan:ok 3");
    expect(html).toContain("Allocation");
    expect(html).toContain("100% cash · 0% deployed");
  });

  it("paints only the signed strategy-table cells, never the whole row", () => {
    const model = buildPortfolioPage(payload().portfolio);
    const html = renderToStaticMarkup(<PortfolioPage model={model} />);
    const row = model.strategyTable.rows[0]!;
    const neg = [...html.matchAll(/class="is-neg"[^>]*>([^<]*)</g)].map((m) => m[1]);
    // Return + Max DD are the signed cells; Equity is a level and
    // Gross/Legs/Trades/Status are categorical, so they stay ink.
    const tonedIdx = row.cells
      .map((c, i) => (neg.includes(c) ? i : -1))
      .filter((i) => i >= 0);
    expect(tonedIdx).toEqual([2, 3]);
  });

  it("renders honest em dashes for ratio-class cells below 30 rows", () => {
    const html = renderToStaticMarkup(
      <PortfolioPage model={buildPortfolioPage(payload().portfolio)} />,
    );
    expect(html).toContain("td-na");
    expect(html).toContain("need 30 equity rows");
    expect(html).toContain("(5 present)");
  });

  it("mounts the combined equity chart and the per-book relative chart as static SVG", () => {
    const html = renderToStaticMarkup(
      <PortfolioPage model={buildPortfolioPage(payload().portfolio)} />,
    );
    expect(html).toContain("Combined equity");
    expect(html).toContain("Return since start · by book");
    expect(html).toContain("<svg");
  });

  it("seeds the static viewBox from the panel box so no-JS glyphs scale uniformly", () => {
    const html = renderToStaticMarkup(
      <PortfolioPage model={buildPortfolioPage(payload().portfolio)} />,
    );
    // wide 1.55fr panel and narrow 1fr panel (PRINT_CHART_BOX, useChartLayout
    // floors vbW at 280) — NOT the 0 0 1000 fallback that squeezes text
    expect(html).toContain('viewBox="0 0 439 190"');
    expect(html).toContain('viewBox="0 0 280 190"');
    expect(html).not.toContain('viewBox="0 0 1000');
  });

  it("renders the dashed start reference inside the widened equity domain", () => {
    const html = renderToStaticMarkup(
      <PortfolioPage model={buildPortfolioPage(payload().portfolio)} />,
    );
    expect(html).toContain("ts-ref-line");
    expect(html).toContain("ts-ref-dashed");
    expect(html).toContain("start $26,250.37");
    // equity ticks carry decimals so adjacent labels differ
    expect(html).toContain("$26.");
  });

  it("reserves a left gutter wide enough for the widest y-axis tick", () => {
    const html = renderToStaticMarkup(
      <PortfolioPage model={buildPortfolioPage(payload().portfolio)} />,
    );
    // .ts-axis is mono 11px: measured in Chrome on this print render,
    // "$104.50K" (8 glyphs) spans 52.94 user units → 6.6175u per glyph. A
    // tick is right-aligned 8u left of pad.left, so its left edge is
    // x - 8 - label.length * 6.6175 and must not fall before x = 0.
    const ADVANCE = 6.6175;
    const ticks = [
      ...html.matchAll(
        /<text x="([\d.]+)"[^>]*text-anchor="end"[^>]*class="ts-axis"[^>]*>([^<]*)<\/text>/g,
      ),
    ].map((m) => ({ x: Number(m[1]), label: m[2] }));
    expect(ticks.length).toBeGreaterThan(0);
    const worst = ticks
      .map((t) => ({ ...t, room: t.x - 8, need: t.label.length * ADVANCE }))
      .reduce((a, b) => (b.need > a.need ? b : a));
    // an 8-glyph "$104.50K"-class tick is present, so the gutter is exercised
    expect(worst.label.length).toBeGreaterThanOrEqual(6);
    expect(worst.room).toBeGreaterThanOrEqual(worst.need);
  });
});

describe("StrategyDocumentPage (static render)", () => {
  it("renders the headline strip with honest dashes and the insufficient-history chip", () => {
    const html = renderToStaticMarkup(
      <StrategyDocumentPage model={buildStrategyDocumentPage(strategy())} />,
    );
    expect(html).toContain("prof-adams-rsps");
    expect(html).toContain("Win rate");
    expect(html).toContain("—");
    expect(html).toContain("13 paper fills · no per-trade pnl");
    expect(html).toContain("insufficient history: 5 of 30 rows");
    expect(html).toContain("Volatility");
    expect(html).toContain("Sharpe");
    expect(html).toContain("Sortino");
  });

  it("renders the flat positions box and the paper fills log", () => {
    const html = renderToStaticMarkup(
      <StrategyDocumentPage
        model={buildStrategyDocumentPage(strategy({ positions: { legs: 0, gross_usd: 0 } }))}
      />,
    );
    expect(html).toContain("<b>Flat</b> — no open positions");
    expect(html).toContain("Trade log · 2 fills");
    expect(html).toContain("Time (UTC)");
    expect(html).toContain("Fee $");
    expect(html).toContain("2 fills");
  });

  it("renders an em dash for positions the payload does not report", () => {
    const html = renderToStaticMarkup(
      <StrategyDocumentPage model={buildStrategyDocumentPage(strategy())} />,
    );
    expect(html).toContain("position legs not reported");
    expect(html).toContain("gross exposure — · —");
    expect(html).not.toContain("no open positions");
  });

  it("renders the equity and drawdown charts as static SVG with a dashed start baseline", () => {
    const html = renderToStaticMarkup(
      <StrategyDocumentPage model={buildStrategyDocumentPage(strategy())} />,
    );
    expect(html).toContain("Equity · USD · dashed = start");
    expect(html).toContain("Drawdown · vs start peak");
    expect(html).toContain("<svg");
    expect(html).toContain("start $26,250.37");
    expect(html).toContain("ts-ref-line ts-ref-tone-mute ts-ref-dashed");
    // static viewBoxes match the panel boxes (uniform glyph scaling)
    expect(html).toContain('viewBox="0 0 439 190"');
    expect(html).toContain('viewBox="0 0 280 190"');
    // equity y ticks carry decimals (a −0.26% week never collapses to "$26K"×4)
    expect(html).toContain("$26.");
  });

  it("omits chart panels entirely below two equity rows", () => {
    const html = renderToStaticMarkup(
      <StrategyDocumentPage
        model={buildStrategyDocumentPage(strategy({ equity_curve: [{ t: "2026-11-18", v: 26250.37 }] }))}
      />,
    );
    expect(html).not.toContain("<svg");
  });
});
