/**
 * Bridge tests — the digiquant paper adapter's emitted artifacts (TearsheetData
 * 1.4 + honesty envelopes) → the document payload this renderer consumes.
 *
 * The point of the bridge is that the two leaves never had to agree on a unit
 * or an envelope: the adapter emits percentage points, the renderer multiplies
 * fractions by 100, and a missing value is encoded in an envelope rather than
 * in the number. These tests pin the mapping, the unit conversion, and the
 * honesty suppression on the shapes the adapter actually emits.
 */
import { describe, expect, it } from "vitest";
import {
  buildPortfolioPage,
  buildStrategyDocumentPage,
  fromTearsheetData,
  type PaperBookJson,
  type PaperMetricEnvelope,
  type PaperPortfolioJson,
} from "./document-model";

function envelope(value: number | null, over: Partial<PaperMetricEnvelope> = {}): PaperMetricEnvelope {
  return {
    value,
    available: value !== null,
    reason: value === null ? "insufficient_equity_rows" : null,
    detail: value === null ? "1 of 30 equity rows" : "",
    n: 1,
    need: 30,
    coverage: { start: "2026-11-18", end: "2026-11-18", rows: 1 },
    ...over,
  };
}

function bookJson(over: Partial<PaperBookJson> = {}): PaperBookJson {
  return {
    schema_version: "1.4",
    strategy: "prof-adams-rsps",
    symbol: "MULTI",
    engine: "paper",
    generated_at: "2026-11-18T11:08:01Z",
    period_start: "2026-11-18",
    period_end: "2026-11-18",
    initial_capital: 26250.37,
    final_equity: 26179.558677,
    net_profit_pct: 0.0,
    max_drawdown_pct: 0.0,
    sharpe_ratio: null,
    sortino_ratio: null,
    calmar_ratio: null,
    profit_factor: null,
    win_rate_pct: null,
    total_trades: 2,
    equity_curve: [{ t: "2026-11-18", v: 26179.558677 }],
    drawdown_curve: [{ t: "2026-11-18", v: -0.27 }],
    trades: [
      {
        n: 1,
        direction: "short",
        entry_label: "ETH",
        entry_date: "2026-11-18T00:14:01Z",
        entry_price: 1821.85,
        qty: 0.1215,
        exit_reason: "paper_fill",
        pnl: 0,
      },
      {
        n: 2,
        direction: "long",
        entry_label: "SOL",
        entry_date: "2026-11-18T11:08:01Z",
        entry_price: 74.3405,
        qty: 2.79,
        exit_reason: "paper_fill",
        pnl: 0,
      },
    ],
    notes: ["coverage 2026-11-18..2026-11-18 (1 equity rows)"],
    current_signal: { position: "flat", entry_label: "paper", last_signal_date: "2026-11-18" },
    ...over,
  };
}

function portfolioJson(over: Partial<PaperPortfolioJson> = {}): PaperPortfolioJson {
  return {
    schema_version: "1.4",
    artifact: "paper_portfolio",
    mode: "paper",
    generated_at: "2026-11-18T11:08:01Z",
    data_source: "paper sqlite d17.sqlite · read-only",
    books: [
      {
        strategy: "prof-adams-rsps",
        symbol: "MULTI",
        initial_capital: 26250.37,
        final_equity: 26179.558677,
        net_profit: 0.0,
        net_profit_pct: 0.0,
        max_drawdown_pct: 0.0,
        total_trades: 2,
        fills: 2,
        equity_rows: 1,
        coverage: { start: "2026-11-18", end: "2026-11-18", rows: 1 },
        metrics: {
          total_return: envelope(0.0),
          max_drawdown: envelope(0.0),
          volatility: envelope(null),
          sharpe: envelope(null),
          sortino: envelope(null),
          win_rate: envelope(null, { reason: "no_closed_trade_pnl_source" }),
          profit_factor: envelope(null),
          calmar: envelope(null),
          avg_trade: envelope(null),
          trades: envelope(2),
        },
      },
    ],
    portfolio: {
      book_count: 1,
      initial_capital: 26250.37,
      final_equity: 26179.558677,
      aggregate_basis: "common_days_all_books",
      coverage: { start: "2026-11-18", end: "2026-11-18", rows: 1 },
      equity_curve: [{ t: "2026-11-18", v: 26179.558677 }],
      metrics: {
        total_return: envelope(null, { value: null, detail: "1 of 2 common equity rows", need: 2 }),
        max_drawdown: envelope(null, { detail: "1 of 2 common equity rows", need: 2 }),
        volatility: envelope(null),
        sharpe: envelope(null),
      },
    },
    warnings: ["allocation copy omitted: the store records no runtime sizing policy"],
    ...over,
  };
}

describe("fromTearsheetData — percentage units", () => {
  it("converts percentage points to the fractions the renderer multiplies", () => {
    const payload = fromTearsheetData({ portfolio: portfolioJson(), books: [bookJson()] });
    const s = payload.strategies[0];
    expect(s.net_profit_pct).toBeCloseTo(0);
    expect(s.max_drawdown_pct).toBeCloseTo(0);
    // −0.27 % in the adapter's points is a −0.0027 fraction here.
    expect(s.drawdown_curve?.[0].v).toBeCloseTo(-0.0027);
    // Equity is USD on both sides and must not be rescaled.
    expect(s.equity_curve[0].v).toBeCloseTo(26179.558677);
  });

  it("renders a −4.12 % adapter return as −4.12 %%", () => {
    const curve = [
      { t: "2026-11-18", v: 26250.37 },
      { t: "2026-11-19", v: 26000.0 },
      { t: "2026-11-20", v: 25168.0 },
    ];
    const p = portfolioJson();
    p.books[0] = { ...p.books[0], net_profit_pct: -4.12, max_drawdown_pct: -7.5 };
    p.portfolio = {
      ...p.portfolio,
      metrics: {
        ...p.portfolio.metrics,
        total_return: envelope(-4.12),
        max_drawdown: envelope(-7.5),
      },
    };
    const payload = fromTearsheetData({
      portfolio: p,
      books: [
        bookJson({
          net_profit_pct: -4.12,
          max_drawdown_pct: -7.5,
          equity_curve: curve,
          drawdown_curve: curve.map((pt) => ({ ...pt, v: -7.5 })),
        }),
      ],
    });
    expect(payload.strategies[0].net_profit_pct).toBeCloseTo(-0.0412);
    const page = buildStrategyDocumentPage(payload.strategies[0]);
    expect(page.kpis.find((k) => k.label === "Return since start")!.value).toBe("-4.12%");
    expect(page.kpis.find((k) => k.label === "Max drawdown")!.value).toBe("-7.50%");
  });

  it("keeps volatility in points but computes the return from fractions", () => {
    const p = portfolioJson();
    const vol = envelope(12.5);
    p.portfolio = { ...p.portfolio, metrics: { ...p.portfolio.metrics, volatility: vol } };
    p.books[0] = { ...p.books[0], metrics: { ...p.books[0].metrics, volatility: vol } };
    const payload = fromTearsheetData({ portfolio: p, books: [bookJson()] });
    expect(payload.portfolio.volatility_pct).toBe(12.5);
    expect(payload.strategies[0].volatility_pct).toBe(12.5);
    // The page still applies the 30-row gate: one row → dash, not 12.50 %.
    const page = buildStrategyDocumentPage(payload.strategies[0]);
    expect(page.riskLine.find((r) => r.label === "Volatility")!.text).toBe("—");
  });
});

describe("fromTearsheetData — honesty envelopes stay suppressed", () => {
  it("never turns an unavailable envelope into a number", () => {
    const payload = fromTearsheetData({ portfolio: portfolioJson(), books: [bookJson()] });
    const page = buildStrategyDocumentPage(payload.strategies[0]);
    expect(page.kpis.find((k) => k.label === "Return since start")!.value).toBe("—");
    expect(page.kpis.find((k) => k.label === "Win rate")!.value).toBe("—");
    expect(page.riskLine.map((r) => r.text)).toEqual(["—", "—", "—"]);
    expect(page.drawdown).toBeNull();
    expect(page.equity).toBeNull();
  });

  it("an empty book renders dashes instead of crashing the portfolio page", () => {
    const empty = bookJson({
      strategy: "ghost-book",
      symbol: "",
      total_trades: 0,
      equity_curve: [],
      drawdown_curve: [],
      trades: [],
      notes: ["0 equity rows"],
      current_signal: { position: "flat" },
    });
    const p = portfolioJson();
    p.books = [
      {
        strategy: "ghost-book",
        symbol: "",
        initial_capital: 0,
        final_equity: 0,
        net_profit: 0,
        net_profit_pct: 0,
        max_drawdown_pct: 0,
        total_trades: 0,
        fills: 0,
        equity_rows: 0,
        coverage: { start: "", end: "", rows: 0 },
        metrics: { total_return: envelope(0), max_drawdown: envelope(0) },
      },
    ];
    p.portfolio = {
      ...p.portfolio,
      book_count: 1,
      equity_curve: [],
      coverage: { start: "", end: "", rows: 0 },
    };
    const payload = fromTearsheetData({ portfolio: p, books: [empty] });
    const page = buildPortfolioPage(payload.portfolio);
    expect(page.kpis.find((k) => k.label === "Day")!.value).toBe("—");
    expect(page.combinedEquity).toBeNull();
    expect(page.strategyTable.rows[0].cells[2]).toBe("—");
    expect(payload.as_of).toBe("2026-11-18 close");
  });
});

describe("fromTearsheetData — contract mapping", () => {
  it("maps fills 1:1 and marks fees unknown rather than zero", () => {
    const payload = fromTearsheetData({ portfolio: portfolioJson(), books: [bookJson()] });
    const s = payload.strategies[0];
    expect(s.paper_fills).toHaveLength(2);
    expect(s.paper_fills![0]).toMatchObject({
      t: "2026-11-18T00:14:01Z",
      symbol: "ETH",
      side: "sell",
      size: 0.1215,
      price: 1821.85,
      fee: null,
    });
    const page = buildStrategyDocumentPage(s);
    expect(page.fills!.rows[0].cells[5]).toBe("—");
    expect(page.fills!.foot).toContain("fees not carried by the payload");
  });

  it("omits the allocation bar when the adapter omits the allocation block", () => {
    const payload = fromTearsheetData({ portfolio: portfolioJson(), books: [bookJson()] });
    const page = buildPortfolioPage(payload.portfolio);
    expect(page.allocation.cashPct).toBeNull();
    expect(page.allocation.deployedPct).toBeNull();
    expect(page.allocation.note).toContain("allocation omitted");
  });

  it("has no runner health to report and says so instead of zeroes", () => {
    const payload = fromTearsheetData({ portfolio: portfolioJson(), books: [bookJson()] });
    const page = buildPortfolioPage(payload.portfolio);
    expect(page.healthRows.find((r) => r.label === "ticks / failures")!.value).toBe("—");
    expect(payload.portfolio.health.network).toBe("not reported");
  });

  it("carries the adapter's warnings as the alerts line and its provenance", () => {
    const payload = fromTearsheetData({ portfolio: portfolioJson(), books: [bookJson()] });
    expect(payload.portfolio.alerts_batched).toContain("allocation copy omitted");
    expect(payload.provenance).toContain("d17.sqlite");
    expect(payload.provenance).toContain("TearsheetData 1.4");
    expect(payload.schema_version).toBe("1.4-doc");
    expect(payload.as_of).toBe("2026-11-18 close");
  });
});

describe("fromTearsheetData — common-day basis", () => {
  it("restricts every book's series to days every book reports", () => {
    const a = bookJson({
      strategy: "btc-long-short",
      symbol: "BTC",
      equity_curve: [
        { t: "2026-11-17", v: 100 },
        { t: "2026-11-18", v: 101 },
      ],
    });
    const b = bookJson({
      strategy: "eth-long-short",
      symbol: "ETH",
      equity_curve: [{ t: "2026-11-18", v: 200 }],
    });
    const p = portfolioJson();
    p.books = [
      { ...p.books[0], strategy: "btc-long-short", symbol: "BTC", fills: 1 },
      { ...p.books[0], strategy: "eth-long-short", symbol: "ETH", fills: 1 },
    ];
    p.portfolio = {
      ...p.portfolio,
      book_count: 2,
      coverage: { start: "2026-11-18", end: "2026-11-18", rows: 1 },
      equity_curve: [{ t: "2026-11-18", v: 301 }],
    };
    const payload = fromTearsheetData({ portfolio: p, books: [a, b] });
    expect(payload.portfolio.books[0].points).toEqual([{ t: "2026-11-18", v: 101 }]);
    expect(payload.portfolio.books[1].points).toEqual([{ t: "2026-11-18", v: 200 }]);
  });
});

describe(`fromTearsheetData — exposure is measured data or ${"\u2014"}`, () => {
  it("never turns absent position marks into a measured $0.00 / 0 legs", () => {
    const payload = fromTearsheetData({ portfolio: portfolioJson(), books: [bookJson()] });
    // The adapter reports no marks: the strategy row and the book row are null.
    expect(payload.strategies[0].positions).toBeNull();
    expect(payload.portfolio.books[0].gross_usd).toBeNull();
    expect(payload.portfolio.books[0].legs).toBeNull();
    expect(payload.portfolio.gross_exposure_usd).toBeNull();

    const strategyPage = buildStrategyDocumentPage(payload.strategies[0]);
    expect(strategyPage.positions).toBeNull();
    expect(strategyPage.subtitle).toContain("positions —");

    const portfolioPage = buildPortfolioPage(payload.portfolio);
    const exposure = portfolioPage.kpis.find((k) => k.label === "Gross exposure")!;
    expect(exposure.value).toBe("—");
    expect(exposure.sub).toBe("—");
    const row = portfolioPage.strategyTable.rows[0].cells;
    expect(row[4]).toBe("—"); // Gross
    expect(row[5]).toBe("—"); // Legs
  });

  it("renders exposure and legs when the payload actually reports them", () => {
    const p = portfolioJson();
    p.books[0] = { ...p.books[0], gross_usd: 1200.5, legs: 3 };
    p.portfolio = { ...p.portfolio, gross_exposure_usd: 1200.5 };
    const payload = fromTearsheetData({ portfolio: p, books: [bookJson()] });

    expect(payload.portfolio.books[0]).toMatchObject({ gross_usd: 1200.5, legs: 3 });
    const portfolioPage = buildPortfolioPage(payload.portfolio);
    const exposure = portfolioPage.kpis.find((k) => k.label === "Gross exposure")!;
    expect(exposure.value).toBe("$1,200.50");
    expect(exposure.sub).toBe("3 legs");
    expect(portfolioPage.strategyTable.rows[0].cells[4]).toBe("$1,200.50");
    expect(portfolioPage.strategyTable.rows[0].cells[5]).toBe("3");

    const strategyPage = buildStrategyDocumentPage(payload.strategies[0]);
    expect(strategyPage.positions).toEqual({ legs: 3, grossUsd: 1200.5 });
    expect(strategyPage.subtitle).toContain("positions 3 legs");
  });

  it("keeps a genuinely flat book's measured zero when it is reported", () => {
    const p = portfolioJson();
    p.books[0] = { ...p.books[0], gross_usd: 0, legs: 0 };
    p.portfolio = { ...p.portfolio, gross_exposure_usd: 0 };
    const page = buildPortfolioPage(fromTearsheetData({ portfolio: p, books: [bookJson()] }).portfolio);
    const exposure = page.kpis.find((k) => k.label === "Gross exposure")!;
    expect(exposure.value).toBe("$0.00");
    expect(exposure.sub).toBe("0 legs");
  });

  it("treats a payload that omits the exposure keys entirely as unreported", () => {
    // The render fixture used to hand-write {"gross_usd": 0, "legs": 0}; a
    // payload that simply has no such keys is the honest shape, and it must
    // render the same dash as an explicit null rather than crash on undefined.
    const payload = fromTearsheetData({ portfolio: portfolioJson(), books: [bookJson()] });
    const stripped = {
      ...payload.portfolio,
      gross_exposure_usd: undefined,
      books: payload.portfolio.books.map((b) => ({ ...b, gross_usd: undefined, legs: undefined })),
    } as unknown as typeof payload.portfolio;
    const page = buildPortfolioPage(stripped);
    const exposure = page.kpis.find((k) => k.label === "Gross exposure")!;
    expect(exposure.value).toBe("—");
    expect(exposure.sub).toBe("—");
    expect(page.strategyTable.rows[0].cells[4]).toBe("—");
    expect(page.strategyTable.rows[0].cells[5]).toBe("—");
  });
});

describe("buildPortfolioPage — combined series order", () => {
  const base = () => fromTearsheetData({ portfolio: portfolioJson(), books: [bookJson()] }).portfolio;

  it("sums the union in date order, not book insertion order", () => {
    const late = {
      id: "late",
      short: "LATE",
      equity_start: 100,
      equity: 102,
      return_pct: 0.02,
      max_drawdown_pct: 0,
      gross_usd: 0,
      legs: 0,
      trades: 1,
      status: "traded",
      points: [
        { t: "2026-11-20", v: 102 },
        { t: "2026-11-18", v: 101 },
      ],
    };
    const early = {
      ...late,
      id: "early",
      points: [
        { t: "2026-11-19", v: 201 },
        { t: "2026-11-18", v: 200 },
      ],
    };
    const page = buildPortfolioPage({ ...base(), books: [late, early] });
    expect(page.combinedEquity!.points.map((pt) => pt.t)).toEqual([
      "2026-11-18",
      "2026-11-19",
      "2026-11-20",
    ]);
    expect(page.combinedEquity!.points.map((pt) => pt.v)).toEqual([301, 201, 102]);
  });

  it("is deterministic regardless of the input order", () => {
    const mk = (id: string, points: { t: string; v: number }[]) => ({
      id,
      short: id.toUpperCase(),
      equity_start: 100,
      equity: 100,
      return_pct: 0,
      max_drawdown_pct: 0,
      gross_usd: 0,
      legs: 0,
      trades: 0,
      status: "flat",
      points,
    });
    const a = mk("a", [
      { t: "2026-11-20", v: 3 },
      { t: "2026-11-18", v: 1 },
    ]);
    const b = mk("b", [
      { t: "2026-11-19", v: 5 },
      { t: "2026-11-18", v: 2 },
    ]);
    const one = buildPortfolioPage({ ...base(), books: [a, b] }).combinedEquity!.points;
    const two = buildPortfolioPage({ ...base(), books: [b, a] }).combinedEquity!.points;
    expect(one).toEqual(two);
    expect(one.map((pt) => pt.t)).toEqual(["2026-11-18", "2026-11-19", "2026-11-20"]);
  });
});
