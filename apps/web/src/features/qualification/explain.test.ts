import { describe, expect, it } from "vitest";
import {
  evidenceLink,
  sourceText,
  formatValue,
  missingSummary,
  resultLabel,
  scoreHeadline,
  splitList,
  statusText,
  weightTotal,
} from "./explain";
import type { Score } from "./types";

const base: Score = {
  id: "s1",
  lead_id: "l1",
  score: 72,
  scale: 100,
  confidence: 0.8,
  result: "needs_research",
  effective_result: "needs_research",
  criteria: [],
  missing: [
    { criterion: "need", facts: ["stated_need"], weight_at_stake: "25.00" },
    { criterion: "timing", facts: ["timing_signal"], weight_at_stake: "15.00" },
    { exclusion: "country", reason: "Not served" },
  ],
  reason_codes: [],
  exclusions: [],
  missing_potential: 40,
  icp_profile_id: "i1",
  rule_version: 4,
  qualify_threshold: 60,
  engine_version: "score-engine/1",
  as_of: "2026-12-01",
  input_hash: "x",
  evidence_changed: false,
  overrides: [],
  created_by: null,
  created_at: "2026-12-01T00:00:00Z",
};

describe("qualification wording", () => {
  it("never shows a score without confidence and rule version", () => {
    expect(scoreHeadline(base)).toBe("Score 72/100 · Confidence 0.80 · Rule version 4");
  });

  it("labels results in words", () => {
    expect(resultLabel("needs_research")).toBe("Needs research");
    expect(resultLabel("not_qualified")).toBe("Not qualified");
  });

  it("explains missing evidence as not counted against the lead", () => {
    expect(missingSummary(base)).toBe(
      "No evidence yet for stated need and timing signal. Up to 40 points are not counted against this lead. Exclusion not checked yet: country.",
    );
    expect(missingSummary({ ...base, missing: [] })).toBeNull();
  });

  it("describes criterion status without calling missing data negative", () => {
    expect(statusText("missing")).toBe("No evidence yet (not counted against)");
    expect(statusText("unmatched")).toBe("Does not match");
    expect(statusText("partial")).toBe("Partly matches");
  });

  it("formats fact values", () => {
    expect(formatValue("employee_count", 1200)).toBe("1,200 employees");
    expect(formatValue("budget_signal", "likely")).toBe("Likely");
    expect(formatValue("job_title", "COO")).toBe("COO");
  });

  it("only links https sources", () => {
    expect(evidenceLink("https://a.example/x")).toBe("https://a.example/x");
    expect(evidenceLink("lead-source:1#row 3")).toBeNull();
    expect(evidenceLink("javascript:alert(1)")).toBeNull();
  });

  it("names lead-record sources in words", () => {
    expect(sourceText("lead-source:913e04a6#row 2")).toBe("Lead record, row 2");
    expect(sourceText("lead-source:913e04a6#manual")).toBe("Lead record, added manually");
    expect(sourceText("https://a.example/x")).toBe("a.example/x");
  });

  it("parses comma lists and totals weights", () => {
    expect(splitList(" Logistics, ,Retail ,")).toEqual(["Logistics", "Retail"]);
    expect(
      weightTotal({
        company_fit: 30,
        need: 25,
        role: 15,
        timing: 15,
        commercial: 10,
        data_confidence: 5,
      }),
    ).toBe(100);
  });
});
