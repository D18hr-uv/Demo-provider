import type { Approval, Step } from "./types";

const STATUS: Record<string, string> = {
  queued: "Queued",
  running: "Running",
  waiting_approval: "Waiting for approval",
  paused: "Paused",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
};

export const runStatusLabel = (status: string): string => STATUS[status] ?? status;

export const isLive = (status: string): boolean => status === "queued" || status === "running";

export const isFinished = (status: string): boolean =>
  status === "completed" || status === "failed" || status === "cancelled";

const REASONS: Record<string, string> = {
  POLICY_PASS: "allowed by policy",
  APPROVAL_REQUIRED: "needs a person's approval",
  KILL_SWITCH: "the emergency stop is on",
  TOOL_NOT_GRANTED: "this tool is not granted to the agent",
  SCOPE_NOT_GRANTED: "the agent lacks a required scope",
  AGENT_NOT_ACTIVE: "the agent is not active",
  UNKNOWN_TOOL: "unknown tool",
  MISSING_POLICY_INPUT: "policy inputs were missing, so it failed closed",
};

export const reasonText = (codes: string[]): string => codes.map((c) => REASONS[c] ?? c).join("; ");

const ERRORS: Record<string, string> = {
  POLICY_DENIED: "An action was blocked by policy, so the run stopped.",
  STEP_BUDGET_EXCEEDED: "The run reached its step limit.",
  INVALID_TOOL_INPUT: "A planned action had invalid input, so it was not run.",
  APPROVAL_INVALID: "An approval did not match its action, so nothing was run.",
  WORKER_FAILED: "The action kept failing after retries.",
  WORKER_GAVE_UP: "Workers kept stopping mid-run, so the run was given up.",
};

export const errorText = (code: string | null): string => (code ? (ERRORS[code] ?? code) : "");

const KINDS: Record<string, string> = {
  started: "Started",
  plan: "Plan",
  approval_requested: "Approval requested",
  approval_decided: "Approval decision",
  tool_result: "Result",
  blocked: "Blocked",
  skipped: "Skipped",
  paused: "Paused",
  resumed: "Resumed",
  cancelled: "Cancelled",
  completed: "Completed",
  failed: "Failed",
};

const OUTCOMES: Record<string, string> = {
  ALLOW: "allowed",
  REQUIRE_APPROVAL: "needs approval",
  DENY: "denied",
};

export function stepLabel(step: Step): string {
  if (step.kind === "policy") {
    const outcome = String(step.data.outcome ?? "");
    return `Policy: ${OUTCOMES[outcome] ?? outcome}`;
  }
  return KINDS[step.kind] ?? step.kind;
}

export function actionTitle(a: Pick<Approval, "tool_name" | "input" | "lead_name">): string {
  const who = a.lead_name ?? "the lead";
  switch (a.tool_name) {
    case "email.send":
      return `Send email to ${String(a.input.to ?? who)}`;
    case "meeting.book":
      return `Book a meeting with ${who}`;
    case "crm.note.create":
      return `Add a note to ${who}`;
    default:
      return `Run ${a.tool_name}`;
  }
}

export function expiresIn(iso: string, now: Date = new Date()): string {
  const minutes = Math.floor((new Date(iso).getTime() - now.getTime()) / 60000);
  if (minutes <= 0) return "expired";
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return h > 0 ? `in ${h} h ${m} min` : `in ${m} min`;
}

export const shortHash = (hash: string): string => hash.slice(0, 12);

const RUNNERS = new Set(["owner", "admin", "sales_manager", "sales_member"]);
const CONTROLLERS = new Set(["owner", "admin", "sales_manager"]);
const DECIDERS = new Set(["owner", "admin", "sales_manager", "approver"]);

export const canRun = (role: string | undefined): boolean => RUNNERS.has(role ?? "");
export const canControl = (role: string | undefined): boolean => CONTROLLERS.has(role ?? "");
export const canDecide = (role: string | undefined): boolean => DECIDERS.has(role ?? "");
export const canStop = (role: string | undefined): boolean => role === "owner" || role === "admin";
