import { describe, expect, it } from "vitest";
import {
  actionTitle,
  canControl,
  canDecide,
  canRun,
  errorText,
  expiresIn,
  isLive,
  reasonText,
  runStatusLabel,
  shortHash,
  stepLabel,
} from "./format";
import type { Approval, Step } from "./types";

const step = (over: Partial<Step>): Step => ({
  seq: 1,
  kind: "policy",
  tool_name: "lead.read",
  summary: "Policy ALLOW for lead.read.",
  data: {},
  decision_id: null,
  created_at: "2026-12-01T10:00:00Z",
  ...over,
});

const approval = (over: Partial<Approval>): Approval =>
  ({
    id: "a1",
    tool_name: "email.send",
    input: { to: "aarav@kestrel.example", subject: "Hi", body: "Body" },
    ...over,
  }) as Approval;

describe("run status", () => {
  it("labels every status in plain words", () => {
    expect(runStatusLabel("waiting_approval")).toBe("Waiting for approval");
    expect(runStatusLabel("completed")).toBe("Completed");
    expect(runStatusLabel("something_new")).toBe("something_new");
  });
  it("only queued and running runs are live (polled)", () => {
    expect(isLive("queued")).toBe(true);
    expect(isLive("running")).toBe(true);
    expect(isLive("waiting_approval")).toBe(false);
    expect(isLive("paused")).toBe(false);
  });
});

describe("reasons and errors", () => {
  it("explains reason codes in plain words, keeping unknown codes", () => {
    expect(reasonText(["APPROVAL_REQUIRED"])).toBe("needs a person's approval");
    expect(reasonText(["KILL_SWITCH"])).toBe("the emergency stop is on");
    expect(reasonText(["TOOL_NOT_GRANTED", "NEW_CODE"])).toBe(
      "this tool is not granted to the agent; NEW_CODE",
    );
    expect(reasonText([])).toBe("");
  });
  it("explains run error codes", () => {
    expect(errorText("POLICY_DENIED")).toMatch(/blocked by policy/i);
    expect(errorText(null)).toBe("");
    expect(errorText("ODD")).toBe("ODD");
  });
});

describe("steps", () => {
  it("labels policy steps with the outcome", () => {
    expect(stepLabel(step({ data: { outcome: "ALLOW" } }))).toBe("Policy: allowed");
    expect(stepLabel(step({ data: { outcome: "REQUIRE_APPROVAL" } }))).toBe(
      "Policy: needs approval",
    );
    expect(stepLabel(step({ data: { outcome: "DENY" } }))).toBe("Policy: denied");
  });
  it("labels other kinds", () => {
    expect(stepLabel(step({ kind: "tool_result" }))).toBe("Result");
    expect(stepLabel(step({ kind: "approval_requested" }))).toBe("Approval requested");
    expect(stepLabel(step({ kind: "odd_kind" }))).toBe("odd_kind");
  });
});

describe("approvals", () => {
  it("states the exact action", () => {
    expect(actionTitle(approval({}))).toBe("Send email to aarav@kestrel.example");
    expect(
      actionTitle(approval({ tool_name: "meeting.book", lead_name: "Aarav", input: {} })),
    ).toBe("Book a meeting with Aarav");
    expect(actionTitle(approval({ tool_name: "crm.note.create", lead_name: "Aarav" }))).toBe(
      "Add a note to Aarav",
    );
    expect(actionTitle(approval({ tool_name: "x.y" }))).toBe("Run x.y");
  });
  it("counts down to expiry", () => {
    const now = new Date("2026-12-01T10:00:00Z");
    expect(expiresIn("2026-12-02T09:30:00Z", now)).toBe("in 23 h 30 min");
    expect(expiresIn("2026-12-01T10:05:00Z", now)).toBe("in 5 min");
    expect(expiresIn("2026-12-01T09:59:00Z", now)).toBe("expired");
  });
  it("shortens hashes for display", () => {
    expect(shortHash("abcdef0123456789abcdef")).toBe("abcdef012345");
  });
});

describe("permissions mirror the API", () => {
  it("who can run, control and decide", () => {
    expect(canRun("sales_member")).toBe(true);
    expect(canRun("analyst")).toBe(false);
    expect(canControl("sales_manager")).toBe(true);
    expect(canControl("sales_member")).toBe(false);
    expect(canDecide("approver")).toBe(true);
    expect(canDecide("sales_member")).toBe(false);
    expect(canDecide(undefined)).toBe(false);
  });
});
