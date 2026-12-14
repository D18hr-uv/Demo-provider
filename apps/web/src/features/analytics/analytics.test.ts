import { describe, expect, it } from "vitest";
import { byCategory, fractionText, type Metric, valueText } from "./analytics";

const base: Metric = {
  key: "k",
  label: "L",
  category: "funnel",
  value: 3,
  unit: "count",
  numerator: 3,
  denominator: null,
  definition: "d",
  period: { from: "2026-12-01T00:00:00+00:00", to: "2027-01-01T00:00:00+00:00" },
  timezone: "UTC",
  source: "leads",
  excluded: "None",
  kind: "observed",
  computed_at: "2026-12-14T00:00:00+00:00",
  note: null,
  link: null,
};

describe("metric text", () => {
  it("shows counts, percents and minutes", () => {
    expect(valueText(base)).toBe("3");
    expect(valueText({ ...base, unit: "percent", value: 66.7 })).toBe("66.7%");
    expect(valueText({ ...base, unit: "minutes", value: 25 })).toBe("25 min");
  });

  it("never shows a made-up zero for a rate with no data", () => {
    expect(valueText({ ...base, unit: "percent", value: null, note: "no data in period" })).toBe(
      "No data",
    );
  });

  it("states the fraction behind a rate", () => {
    expect(fractionText({ ...base, unit: "percent", numerator: 2, denominator: 3 })).toBe("2 of 3");
    expect(fractionText(base)).toBeNull();
  });

  it("groups metrics by category in a fixed order", () => {
    const groups = byCategory([
      { ...base, key: "a", category: "outcome" },
      { ...base, key: "b", category: "activity" },
      { ...base, key: "c", category: "funnel" },
    ]);
    expect(groups.map(([c]) => c)).toEqual(["activity", "funnel", "outcome"]);
  });
});
