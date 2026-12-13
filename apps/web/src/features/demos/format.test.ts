import { describe, expect, it } from "vitest";
import {
  canManageAvailability,
  canManageDemos,
  canScheduleDemos,
  endReasonText,
  inviteStateText,
  publishStateText,
  saveStatusText,
  sessionStatusText,
  utcText,
  zonedToIso,
} from "./format";
import { groupSlots } from "./format";

describe("demo format helpers", () => {
  it("shows publish state with the version", () => {
    expect(publishStateText({ current_version: null, has_changes: false })).toBe(
      "Draft · not published",
    );
    expect(publishStateText({ current_version: 2, has_changes: false })).toBe("Published v2");
    expect(publishStateText({ current_version: 2, has_changes: true })).toBe(
      "Published v2 · unpublished changes",
    );
  });

  it("shows autosave status and revision", () => {
    expect(saveStatusText("saving", 3)).toBe("Saving…");
    expect(saveStatusText("saved", 4)).toBe("Saved · draft revision 4");
    expect(saveStatusText("error", 4, "Reload")).toBe("Not saved: Reload");
  });

  it("names session and invite states in words", () => {
    expect(sessionStatusText("waiting")).toBe("Lobby open");
    expect(sessionStatusText("no_show")).toBe("No-show");
    expect(inviteStateText("used_up")).toBe("All uses taken");
    expect(endReasonText("HOST_NOT_AVAILABLE")).toBe(
      "The AI host could not join, so the demo did not run.",
    );
  });

  it("formats UTC equivalents", () => {
    expect(utcText("2027-03-29T08:00:00+00:00")).toBe("2027-03-29 08:00 UTC");
  });

  it("converts local wall-clock time in a zone to UTC across DST", () => {
    expect(zonedToIso("2027-03-22T09:00", "Europe/London")).toBe("2027-03-22T09:00:00.000Z");
    expect(zonedToIso("2027-03-29T09:00", "Europe/London")).toBe("2027-03-29T08:00:00.000Z");
    expect(zonedToIso("2027-01-11T10:30", "Asia/Kolkata")).toBe("2027-01-11T05:00:00.000Z");
  });

  it("gates actions by role", () => {
    expect(canManageDemos("sales_manager")).toBe(true);
    expect(canManageDemos("sales_member")).toBe(false);
    expect(canScheduleDemos("sales_member")).toBe(true);
    expect(canScheduleDemos("analyst")).toBe(false);
    expect(canManageAvailability("sales_manager")).toBe(false);
  });
});

describe("groupSlots", () => {
  it("groups times under their day and keeps the readable time", () => {
    const g = groupSlots([
      { start_at: "a", label: "", day_label: "Mon 22 Mar", time_label: "09:00 GMT" },
      { start_at: "b", label: "", day_label: "Mon 22 Mar", time_label: "09:30 GMT" },
      { start_at: "c", label: "", day_label: "Tue 23 Mar", time_label: "09:00 GMT" },
    ]);
    expect(g.map(([d]) => d)).toEqual(["Mon 22 Mar", "Tue 23 Mar"]);
    expect(g[0][1].map((s) => s.time_label)).toEqual(["09:00 GMT", "09:30 GMT"]);
  });
});
