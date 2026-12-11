import { describe, expect, it } from "vitest";
import { validatePrice } from "./price";

const ok = {
  label: "Standard",
  amount: "1499.00",
  currency: "INR",
  unit: "per user / month",
  valid_from: "2026-01-01",
  valid_to: "",
};

describe("validatePrice", () => {
  it("accepts a valid open-ended price", () => {
    expect(validatePrice(ok)).toEqual({});
  });

  it("rejects negative, non-numeric and over-precise amounts", () => {
    expect(validatePrice({ ...ok, amount: "-1" }).amount).toBeDefined();
    expect(validatePrice({ ...ok, amount: "abc" }).amount).toBeDefined();
    expect(validatePrice({ ...ok, amount: "1.999" }).amount).toBeDefined();
  });

  it("requires an uppercase three-letter currency", () => {
    expect(validatePrice({ ...ok, currency: "inr" }).currency).toBeDefined();
    expect(validatePrice({ ...ok, currency: "RUPEE" }).currency).toBeDefined();
  });

  it("rejects an end date before the start date but allows the same day", () => {
    expect(validatePrice({ ...ok, valid_to: "2025-12-31" }).valid_to).toBeDefined();
    expect(validatePrice({ ...ok, valid_to: "2026-01-01" })).toEqual({});
  });

  it("requires label, unit and start date", () => {
    const errors = validatePrice({ ...ok, label: " ", unit: "", valid_from: "" });
    expect(Object.keys(errors).sort()).toEqual(["label", "unit", "valid_from"]);
  });
});
