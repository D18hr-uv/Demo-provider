import { describe, expect, it } from "vitest";
import { TAKEOVER_CONFIRM, staffActions } from "./controls";

describe("staffActions", () => {
  it("gives a co-host takeover while the AI presents, and hand-back while a person does", () => {
    expect(staffActions("cohost", "ai", "live")).toEqual(["takeover", "end"]);
    expect(staffActions("cohost", "human", "live")).toEqual(["return", "end"]);
  });
  it("gives an observer nothing", () => {
    expect(staffActions("observer", "ai", "live")).toEqual([]);
  });
  it("offers nothing once the session is over", () => {
    expect(staffActions("cohost", "ai", "completed")).toEqual([]);
  });
  it("explains that the AI is paused before control passes", () => {
    expect(TAKEOVER_CONFIRM).toMatch(/AI host will stop/);
  });
});
