import { describe, expect, it } from "vitest";
import { monthRange, summaryPath, thisMonth } from "./usage";

describe("usage period", () => {
  it("turns a month into a UTC half-open range", () => {
    expect(monthRange("2026-12")).toEqual({
      from: "2026-12-01T00:00:00Z",
      to: "2027-01-01T00:00:00Z",
    });
    expect(monthRange("2026-02")).toEqual({
      from: "2026-02-01T00:00:00Z",
      to: "2026-03-01T00:00:00Z",
    });
  });

  it("defaults to the current UTC month", () => {
    expect(thisMonth(new Date("2026-12-31T23:30:00Z"))).toBe("2026-12");
    expect(thisMonth(new Date("2027-01-01T00:10:00Z"))).toBe("2027-01");
  });

  it("builds the summary path with encoded dates", () => {
    expect(summaryPath("2026-12")).toBe(
      "/api/v1/usage/summary?from=2026-12-01T00%3A00%3A00Z&to=2027-01-01T00%3A00%3A00Z",
    );
  });

  it("rejects a malformed month", () => {
    expect(() => monthRange("2026-13")).toThrow();
    expect(() => monthRange("abc")).toThrow();
  });
});
