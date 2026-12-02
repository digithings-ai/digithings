/** Issue #88: narrow terminals trade the braille lockup for a plain-text
 *  brand, keeping the service URL and status readable. */
import { describe, expect, test } from "bun:test";

import { BRAND_TEXT, headerFits, narrowHeader } from "./header";

const API = "http://127.0.0.1:3000";
const MARK_COLS = 35; // matches src/wordmark.tsx
const STATUS = "configs 404";

describe("devkit header layout", () => {
  test("keeps the mark while the full lockup fits, drops it when narrow", () => {
    expect(headerFits(100, API, MARK_COLS, STATUS)).toBe(true);
    expect(headerFits(40, API, MARK_COLS, STATUS)).toBe(false);
  });

  test("degrades exactly at the lockup width", () => {
    const needed = MARK_COLS + 3 + "devkit".length + 2 + API.length + 2 + STATUS.length + 1;
    expect(headerFits(needed, API, MARK_COLS, STATUS)).toBe(true);
    expect(headerFits(needed - 1, API, MARK_COLS, STATUS)).toBe(false);
  });

  test("a longer status widens the threshold instead of being assumed away", () => {
    const long = "configs unreachable at http://127.0.0.1:3000";
    expect(headerFits(100, API, MARK_COLS, long)).toBe(false);
    expect(headerFits(100, API, MARK_COLS, STATUS)).toBe(true);
    expect(headerFits(220, API, MARK_COLS, long)).toBe(true);
  });

  test("plain-text brand spells out digichat (renderer has no a11y label API)", () => {
    expect(BRAND_TEXT).toBe("digichat devkit");
    expect(narrowHeader(API, "configs 404", 40).brand).toBe("digichat devkit");
  });

  test("narrow detail keeps URL and status readable at 40 columns", () => {
    const { detail } = narrowHeader(API, "configs 404", 40);
    expect(detail).toContain(API);
    expect(detail).toContain("configs 404");
    expect(detail.length).toBeLessThanOrEqual(40);
  });

  test("status survives even when the URL must be clipped", () => {
    const { detail } = narrowHeader(API, "configs 404", 28);
    expect(detail).toContain("configs 404");
    expect(detail.length).toBeLessThanOrEqual(28);
  });
});
