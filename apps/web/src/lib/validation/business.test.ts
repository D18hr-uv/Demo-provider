import { describe, expect, it } from "vitest";
import { validateBusiness } from "@/lib/validation/business";

const valid = {
  display_name: "Northstar Flow",
  industry: "SaaS",
  country: "IN",
  timezone: "Asia/Kolkata",
  language: "en",
  website: "https://northstar.example",
};

describe("validateBusiness", () => {
  it("accepts a valid profile", () => {
    expect(validateBusiness(valid)).toEqual({});
  });

  it("requires core fields", () => {
    expect(Object.keys(validateBusiness({})).sort()).toEqual(
      ["country", "display_name", "industry", "timezone"].sort(),
    );
  });

  it("flags a bad timezone, country and website", () => {
    const errors = validateBusiness({
      ...valid,
      timezone: "Mars/Base",
      country: "in",
      website: "javascript:alert(1)",
    });
    expect(Object.keys(errors).sort()).toEqual(["country", "timezone", "website"]);
  });

  it("allows an empty optional website", () => {
    expect(validateBusiness({ ...valid, website: "" })).toEqual({});
  });
});
