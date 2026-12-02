import { describe, expect, it } from "vitest";
import { bootRequestSuppressed } from "./boot-request";

describe("boot request", () => {
  it("suppresses only the none loading value", () => {
    expect(bootRequestSuppressed("none")).toBe(true);
    expect(bootRequestSuppressed("banner")).toBe(false);
    expect(bootRequestSuppressed("classic")).toBe(false);
    expect(bootRequestSuppressed(null)).toBe(false);
    expect(bootRequestSuppressed(undefined)).toBe(false);
  });
});
