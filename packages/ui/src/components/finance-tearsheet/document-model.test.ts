import { describe, expect, it } from "vitest";
import {
  buildPortfolioPage,
  buildStrategyDocumentPage,
  buildTearsheetDocument,
  drawdownFromEquity,
  type PortfolioBook,
  type TearsheetDocumentPayload,
  type TearsheetDocumentStrategy,
} from "./document-model";

function equity(rows: number, base = 26250.37): { t: string; v: number }[] {
  return Array.from({ length: rows }, (_, i) => ({
    t: `2026-11-${18 + i}`,
    v: base - i * 3.2,
  }));
}

function paperStrategy(overrides: Partial<TearsheetDocumentStrategy> = {}): TearsheetDocumentStrategy {
  return {
    strategy: "prof-adams-rsps",
    symbol: "RSPS",
    short: "RSPS",
    mode: "paper",
    initial_capital: 26250.37,
    final_equity: 26179.56,
    cash: 26182.73,
    equity_curve: equity(5),
    total_trades: 13,
    paper_fills: Array.from({ length: 13 }, (_, i) => ({
      t: `11-20 0${i}:0${i}:00`,
      symbol: "AAPL",
      side: i % 2 === 0 ? ("buy" as const) : ("sell" as const),
      size: 10,
      price: 200 + i,
      fee: 0.02,
    })),
    ...overrides,
  };
}

function book(id: string, short: string, points: { t: string; v: number }[]): PortfolioBook {
  return {
    id,
    short,
    equity_start: 26250.37,
    equity: points[points.length - 1]?.v ?? 26250.37,
    return_pct: -0.0027,
    max_drawdown_pct: -0.0027,
    gross_usd: 0,
    legs: 0,
    trades: id === "prof-adams-rsps" ? 13 : 0,
    status: id === "prof-adams-rsps" ? "traded" : "flat",
    points,
  };
}

function payload(strategies: TearsheetDocumentStrategy[]): TearsheetDocumentPayload {
  const books = strategies.map((s) => book(s.strategy, s.short ?? s.strategy.slice(0, 3).toUpperCase(), s.equity_curve));
  return {
    schema_version: "1.4-doc",
    title: "DIGIQUANT · PAPER UPDATE",
    as_of: "2026-11-22 close",
    mode_line: "PAPER MODE · NO LIVE CAPITAL",
    generated_at: "2026-11-23 00:27Z",
    provenance: "paper sqlite copy 2026-11-23 00:27Z",
    portfolio: {
      title: "Full portfolio",
      subtitle: "4 paper books · combined view",
      badge: "PAPER",
      initial_capital: 26250.37 * strategies.length,
      final_equity: strategies.reduce((a, s) => a + s.final_equity, 0),
      day_pct: 0,
      gross_exposure_usd: 0,
      max_drawdown_pct: -0.0027,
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
    strategies,
  };
}

describe("buildStrategyDocumentPage — honesty gates", () => {
  it("refuses ratio-class figures below 30 equity rows", () => {
    const page = buildStrategyDocumentPage(paperStrategy());
    expect(page.riskLine.map((r) => r.text)).toEqual(["—", "—", "—"]);
    expect(page.insufficient).toBe("insufficient history: 5 of 30 rows");
  });

  it("publishes return and drawdown at 2 rows", () => {
    const page = buildStrategyDocumentPage(paperStrategy({ equity_curve: equity(2) }));
    const ret = page.kpis.find((k) => k.label === "Return since start")!;
    expect(ret.value).toContain("%");
    expect(ret.value).not.toBe("—");
    expect(page.equity).not.toBeNull();
  });

  it("refuses return below 2 rows", () => {
    const page = buildStrategyDocumentPage(paperStrategy({ equity_curve: equity(1) }));
    const ret = page.kpis.find((k) => k.label === "Return since start")!;
    expect(ret.value).toBe("—");
    expect(page.equity).toBeNull();
    expect(page.drawdown).toBeNull();
  });

  it("publishes ratios at 30 rows", () => {
    const page = buildStrategyDocumentPage(
      paperStrategy({ equity_curve: equity(30), sharpe_ratio: 1.4, volatility_pct: 12.5, sortino_ratio: 2.1 }),
    );
    expect(page.riskLine.map((r) => r.text)).toEqual(["12.50%", "1.40", "2.10"]);
    expect(page.insufficient).toBeNull();
  });

  it("a paper book's win rate is an em dash plus the fill count", () => {
    const page = buildStrategyDocumentPage(paperStrategy());
    const wr = page.kpis.find((k) => k.label === "Win rate")!;
    expect(wr.value).toBe("—");
    expect(wr.sub).toBe("13 paper fills · no per-trade pnl");
  });

  it("a counted population below n=10 is REFUSED", () => {
    const page = buildStrategyDocumentPage(
      paperStrategy({ mode: "live", wins: 2, total_trades: 8, paper_fills: undefined }),
    );
    const wr = page.kpis.find((k) => k.label === "Win rate")!;
    expect(wr.value).toContain("REFUSED");
    expect(wr.value).toContain("n=8");
  });

  it("a counted population carries its Wilson CI", () => {
    const page = buildStrategyDocumentPage(
      paperStrategy({ mode: "live", wins: 10, total_trades: 20, paper_fills: undefined }),
    );
    const wr = page.kpis.find((k) => k.label === "Win rate")!;
    expect(wr.value).toContain("95% CI [");
    expect(wr.value).toContain("10/20, n=20");
    expect(wr.value).toContain("LOW SAMPLE");
  });

  it("renders the fills log with a fee footer", () => {
    const page = buildStrategyDocumentPage(paperStrategy());
    expect(page.fills).not.toBeNull();
    expect(page.fills!.columns).toEqual(["Time (UTC)", "Symbol", "Side", "Size", "Price", "Fee $"]);
    expect(page.fills!.rows).toHaveLength(13);
    expect(page.fills!.foot).toContain("13 fills");
    expect(page.fills!.foot).toContain("USD");
  });

  it("flat positions render as zero legs", () => {
    const page = buildStrategyDocumentPage(paperStrategy());
    expect(page.positions).toEqual({ legs: 0, grossUsd: 0 });
  });
});

describe("drawdownFromEquity", () => {
  it("seeds the peak with equity_start", () => {
    const dds = drawdownFromEquity(
      [
        { t: "d1", v: 100 },
        { t: "d2", v: 90 },
        { t: "d3", v: 95 },
      ],
      105,
    );
    expect(dds.map((d) => d.v)).toEqual([100 / 105 - 1, 90 / 105 - 1, 95 / 105 - 1]);
  });

  it("tracks a running peak once equity exceeds the seed", () => {
    const dds = drawdownFromEquity(
      [
        { t: "d1", v: 110 },
        { t: "d2", v: 99 },
      ],
      105,
    );
    expect(dds[0].v).toBe(0);
    expect(dds[1].v).toBe(99 / 110 - 1);
  });
});

describe("buildPortfolioPage", () => {
  it("combines the books into one equity series", () => {
    const page = buildPortfolioPage(payload([paperStrategy(), paperStrategy({ strategy: "btc-long-short", short: "BTC" })]).portfolio);
    expect(page.combinedEquity).not.toBeNull();
    expect(page.combinedEquity!.points).toHaveLength(5);
    expect(page.combinedEquity!.baseline).toBeCloseTo(26250.37 * 2, 2);
  });

  it("builds the combined risk matrix with honest dashes", () => {
    const page = buildPortfolioPage(payload([paperStrategy(), paperStrategy({ strategy: "btc-long-short", short: "BTC" })]).portfolio);
    expect(page.riskMatrix.columns).toEqual(["Combined", "RSPS", "BTC"]);
    const volRow = page.riskMatrix.rows.find((r) => r.metric === "Volatility (ann.)")!;
    expect(volRow.cells.every((c) => c.text === "—" && c.na)).toBe(true);
    const wrRow = page.riskMatrix.rows.find((r) => r.metric === "Win rate")!;
    expect(wrRow.cells.every((c) => c.text === "—" && c.na)).toBe(true);
    const ddRow = page.riskMatrix.rows.find((r) => r.metric === "Max drawdown")!;
    expect(ddRow.cells.every((c) => c.text.includes("%"))).toBe(true);
  });

  it("carries the strategy table and the Alerts & health rows", () => {
    const page = buildPortfolioPage(payload([paperStrategy()]).portfolio);
    expect(page.strategyTable.rows).toHaveLength(1);
    expect(page.strategyTable.columns[0]).toBe("Strategy");
    expect(page.healthRows.map((r) => r.label)).toContain("alerts batched since last update");
    expect(page.events).toContain("plan:ok 3");
    expect(page.events).toContain("latest 2026-11-23 00:18:04");
  });

  it("carries per-book relative series with swappable token swatches", () => {
    const page = buildPortfolioPage(payload([paperStrategy(), paperStrategy({ strategy: "btc-long-short", short: "BTC" })]).portfolio);
    expect(page.bookRelatives).toHaveLength(2);
    expect(page.bookRelatives[0].swatch).toBe("var(--td-series-1)");
    expect(page.bookRelatives[1].swatch).toBe("var(--td-series-2)");
    expect(page.bookRelatives[0].points[0].v).toBeCloseTo(0, 8);
  });
});

describe("buildTearsheetDocument — page order (portfolio first)", () => {
  it("places the portfolio page before the strategy pages", () => {
    const doc = buildTearsheetDocument(
      payload([paperStrategy(), paperStrategy({ strategy: "btc-long-short", short: "BTC" })]),
    );
    expect(doc.pages).toHaveLength(3);
    expect(doc.pages[0].kind).toBe("portfolio");
    expect(doc.pages.slice(1).map((p) => p.kind)).toEqual(["strategy", "strategy"]);
  });

  it("numbers pages via the model (CSS counters cannot know N)", () => {
    const doc = buildTearsheetDocument(payload([paperStrategy()]));
    expect(doc.pages).toHaveLength(2);
    expect(doc.title).toBe("DIGIQUANT · PAPER UPDATE");
    expect(doc.runHeadRight).toBe("PAPER MODE · NO LIVE CAPITAL");
  });
});
