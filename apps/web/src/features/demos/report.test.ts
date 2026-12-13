import { describe, expect, it } from "vitest";
import { actionSummary, costText, durationText, outcomeText } from "./report";

describe("report formatting", () => {
  it("names each outcome in plain words", () => {
    expect(outcomeText("interested")).toBe("Interested");
    expect(outcomeText("follow_up")).toBe("Needs a follow-up");
    expect(outcomeText("not_qualified")).toBe("Not a fit");
    expect(outcomeText("unknown")).toBe("Not clear yet");
  });
  it("formats minor units as money with the currency", () => {
    expect(costText(14400, "INR")).toBe("₹144.00");
    expect(costText(0, "INR")).toBe("₹0.00");
    expect(costText(1999, "USD")).toBe("$19.99");
  });
  it("says how long the demo ran", () => {
    expect(durationText(0)).toBe("Did not start");
    expect(durationText(1)).toBe("1 minute");
    expect(durationText(30)).toBe("30 minutes");
    expect(durationText(75)).toBe("1 h 15 min");
  });
  it("describes a browser action", () => {
    expect(actionSummary({ action: "click", label: "Approve" })).toBe("Clicked Approve");
    expect(actionSummary({ action: "open", label: "Approvals" })).toBe("Opened Approvals");
    expect(actionSummary({ action: "fill", label: "search" })).toBe("Typed into search");
    expect(actionSummary({ action: "inspect", label: "the status" })).toBe("Pointed at the status");
  });
});
