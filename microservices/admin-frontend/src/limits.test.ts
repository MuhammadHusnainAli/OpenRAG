import { describe, expect, it } from "vitest";
import { limitText, parseLimit, shortLimit } from "./limits";

describe("usage limits", () => {
  it("reads numbers the way people write them", () => {
    expect(["1M", "1.5m", "500k", "2,000,000", " 42 ", "0", ""].map(parseLimit)).toEqual([1e6, 1.5e6, 5e5, 2e6, 42, 0, null]);
    expect(["-1", "lots", "1G"].map(parseLimit)).toEqual([undefined, undefined, undefined]);
  });
  it("never shortens a number into a different one", () => {
    for (const n of [1, 999, 1000, 1234, 12_345, 500_000, 1_234_567, 1_500_000, 100_000_000]) {
      expect(parseLimit(shortLimit(n))).toBe(n);
    }
    expect(limitText(0)).toBe("No limit");
  });
});
