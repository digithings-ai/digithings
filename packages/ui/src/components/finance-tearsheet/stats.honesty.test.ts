import { describe, expect, it } from "vitest";
import {
  countedWinRate,
  formatHonestRate,
  MIN_RATIO_ROWS,
  MIN_RETURN_ROWS,
  paperWinRate,
  ratioFromRows,
  returnFromRows,
  REFUSE_FLOOR,
  WARN_FLOOR,
  wilsonInterval,
} from "./stats";

describe("wilsonInterval (port of digiquant.stats.honesty.wilson)", () => {
  it("returns null at n = 0", () => {
    expect(wilsonInterval(0, 0)).toBeNull();
  });

  it("throws on impossible counts", () => {
    expect(() => wilsonInterval(3, 2)).toThrow(/impossible counts/);
    expect(() => wilsonInterval(-1, 5)).toThrow(/impossible counts/);
  });

  it("matches the Wilson bounds for 0/1", () => {
    const w = wilsonInterval(0, 1);
    expect(w).not.toBeNull();
    expect(w!.estimate).toBe(0);
    expect(w!.lo).toBe(0);
    expect(w!.hi).toBeCloseTo(0.79345, 3);
  });

  it("saturates at k = n", () => {
    const w = wilsonInterval(10, 10);
    expect(w!.estimate).toBe(1);
    expect(w!.hi).toBeCloseTo(1, 10);
    expect(w!.lo).toBeCloseTo(0.7225, 3);
  });

  it("brackets the point estimate and never leaves [0, 1]", () => {
    for (let n = 1; n <= 60; n += 7) {
      for (let k = 0; k <= n; k += 3) {
        const w = wilsonInterval(k, n)!;
        expect(w.lo).toBeLessThanOrEqual(w.estimate + 1e-12);
        expect(w.estimate).toBeLessThanOrEqual(w.hi + 1e-12);
        expect(w.lo).toBeGreaterThanOrEqual(0);
        expect(w.hi).toBeLessThanOrEqual(1);
      }
    }
  });
});

describe("formatHonestRate (never a bare percentage)", () => {
  it("REFUSES below the refuse floor", () => {
    expect(formatHonestRate(8, 9)).toBe(`REFUSED — n < ${REFUSE_FLOOR} (n=9)`);
    expect(formatHonestRate(0, 0)).toBe(`REFUSED — n < ${REFUSE_FLOOR} (n=0)`);
  });

  it("publishes k/n with its Wilson 95% CI (LOW SAMPLE below 30)", () => {
    expect(formatHonestRate(8, 20)).toBe(
      "40.0% (8/20, n=20, 95% CI [21.9%, 61.3%]) — LOW SAMPLE (n < 30)",
    );
  });

  it("appends LOW SAMPLE below the warn floor", () => {
    const text = formatHonestRate(8, 29);
    expect(text).toContain("95% CI [");
    expect(text).toContain(`— LOW SAMPLE (n < ${WARN_FLOOR})`);
  });

  it("a full sample publishes without the low-sample flag", () => {
    expect(formatHonestRate(21, 42)).not.toContain("LOW SAMPLE");
  });
});

describe("row floors (mirror-bot tearsheet.ts contract)", () => {
  it("ratio-class figures need 30 equity rows", () => {
    expect(ratioFromRows(29, 1.2)).toBeNull();
    expect(ratioFromRows(MIN_RATIO_ROWS, 1.2)).toBe(1.2);
    expect(ratioFromRows(100, null)).toBeNull();
  });

  it("return and drawdown need 2 rows", () => {
    expect(returnFromRows(1, 0.05)).toBeNull();
    expect(returnFromRows(MIN_RETURN_ROWS, 0.05)).toBe(0.05);
    expect(returnFromRows(30, Number.NaN)).toBeNull();
  });
});

describe("win-rate populations", () => {
  it("a paper fill has no pnl — em dash plus the fill count", () => {
    const wr = paperWinRate(13);
    expect(wr.value).toBe("—");
    expect(wr.note).toBe("13 paper fills · no per-trade pnl");
  });

  it("a counted population is REFUSED below n=10", () => {
    expect(countedWinRate(2, 8)).toBe(`REFUSED — n < ${REFUSE_FLOOR} (n=8)`);
  });

  it("a counted population carries its CI", () => {
    expect(countedWinRate(10, 16)).toContain("95% CI [");
    expect(countedWinRate(10, 16)).toContain("LOW SAMPLE");
  });
});
