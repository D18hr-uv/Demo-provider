import type { Controller } from "./types";

export type StaffAction = "takeover" | "return" | "end";

export const TAKEOVER_CONFIRM =
  "Take over? The AI host will stop speaking and stop showing steps before you are in control. " +
  "Guests are told a person is presenting.";

export const END_CONFIRM = "End the demo for everyone? Every link to it stops working.";

const OPEN = new Set(["waiting", "live", "degraded"]);

/** Which controls a staff member sees in the room (spec "Human control"). */
export function staffActions(role: string, controller: Controller, status: string): StaffAction[] {
  if (role !== "cohost" || !OPEN.has(status)) return [];
  return [controller === "ai" ? "takeover" : "return", "end"];
}
