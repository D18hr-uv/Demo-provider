import { describe, expect, it } from "vitest";
import { LABEL_TEXT, countByStatus, tone } from "./status";

describe("readiness labels", () => {
  it("explains every label in plain words", () => {
    expect(Object.keys(LABEL_TEXT)).toEqual([
      "LOCAL_REAL",
      "SANDBOX_REAL",
      "LIVE_PRODUCTION",
      "SIMULATED",
      "PLANNED",
      "DISABLED",
    ]);
  });

  it("never gives a simulated or planned feature the 'real' colour", () => {
    expect(tone("LOCAL_REAL")).toBe("allow");
    expect(tone("SIMULATED")).toBe("warn");
    expect(tone("PLANNED")).toBe("muted");
    expect(tone("SOMETHING_ELSE")).toBe("muted");
  });

  it("counts capabilities per label", () => {
    expect(
      countByStatus([{ status: "LOCAL_REAL" }, { status: "PLANNED" }, { status: "LOCAL_REAL" }]),
    ).toEqual({
      LOCAL_REAL: 2,
      PLANNED: 1,
    });
  });
});
