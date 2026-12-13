import type { Demo, DemoSummary, DemoType, Invite, SessionStatus, StepKind } from "./types";

export const DEMO_TYPES: readonly (readonly [DemoType, string])[] = [
  ["software", "Software walkthrough"],
  ["api_sandbox", "API or sandbox"],
  ["media", "Slides, PDF or video"],
  ["product_media", "Physical product (media)"],
  ["education", "Course preview"],
  ["services", "Services / case study"],
];

export const STEP_KINDS: readonly (readonly [StepKind, string])[] = [
  ["welcome", "Welcome"],
  ["discovery", "Discovery"],
  ["section", "Section"],
  ["qa", "Questions"],
  ["closing", "Closing"],
];

export function demoTypeLabel(t: DemoType): string {
  return DEMO_TYPES.find(([k]) => k === t)?.[1] ?? t;
}

export function stepKindLabel(k: StepKind): string {
  return STEP_KINDS.find(([v]) => v === k)?.[1] ?? k;
}

/** Draft / published state, always with the version number when there is one. */
export function publishStateText(
  d: Pick<Demo | DemoSummary, "current_version" | "has_changes">,
): string {
  if (d.current_version === null) return "Draft · not published";
  if (d.has_changes) return `Published v${d.current_version} · unpublished changes`;
  return `Published v${d.current_version}`;
}

export type SaveState = "idle" | "saving" | "saved" | "error";

export function saveStatusText(state: SaveState, revision: number, error?: string | null): string {
  if (state === "saving") return "Saving…";
  if (state === "error") return `Not saved: ${error ?? "something went wrong"}`;
  return `Saved · draft revision ${revision}`;
}

const SESSION_TEXT: Record<SessionStatus, string> = {
  scheduled: "Scheduled",
  preparing: "Preparing",
  waiting: "Lobby open",
  live: "Live",
  degraded: "Having trouble",
  completed: "Completed",
  cancelled: "Cancelled",
  no_show: "No-show",
  failed: "Failed",
};

export function sessionStatusText(s: SessionStatus): string {
  return SESSION_TEXT[s] ?? s;
}

export function endReasonText(reason: string | null): string | null {
  if (!reason) return null;
  if (reason === "HOST_NOT_AVAILABLE")
    return "The AI host is not built yet (P9), so the session could not start.";
  if (reason === "NOBODY_JOINED") return "Nobody joined before late entry closed.";
  return reason;
}

const INVITE_TEXT: Record<Invite["state"], string> = {
  active: "Active",
  expired: "Expired",
  revoked: "Revoked",
  used_up: "All uses taken",
};

export function inviteStateText(s: Invite["state"]): string {
  return INVITE_TEXT[s];
}

/** "2027-01-11 09:00 UTC" — the UTC equivalent shown next to every local time. */
export function utcText(iso: string): string {
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())} UTC`;
}

/** A local wall-clock time (from a datetime-local input) in an IANA zone → ISO with offset. */
export function zonedToIso(local: string, timeZone: string): string {
  const [date, time] = local.split("T");
  const [y, m, d] = date.split("-").map(Number);
  const [hh, mm] = time.split(":").map(Number);
  const guess = Date.UTC(y, m - 1, d, hh, mm);
  const offset = (at: number) => {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone,
      hourCycle: "h23",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    }).formatToParts(new Date(at));
    const get = (t: string) => Number(parts.find((x) => x.type === t)?.value);
    const asUtc = Date.UTC(get("year"), get("month") - 1, get("day"), get("hour"), get("minute"));
    return asUtc - at;
  };
  const first = guess - offset(guess);
  const fixed = guess - offset(first);
  return new Date(fixed).toISOString();
}

const MANAGERS = new Set(["owner", "admin", "sales_manager"]);
const SCHEDULERS = new Set(["owner", "admin", "sales_manager", "sales_member"]);

export function canManageDemos(role: string | undefined): boolean {
  return role !== undefined && MANAGERS.has(role);
}

export function canScheduleDemos(role: string | undefined): boolean {
  return role !== undefined && SCHEDULERS.has(role);
}

export function canManageAvailability(role: string | undefined): boolean {
  return role === "owner" || role === "admin";
}

export function sizeText(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export type SlotView = { start_at: string; label: string; day_label: string; time_label: string };

/** Booking-page slots grouped by local day, in order. */
export function groupSlots(slots: SlotView[]): [string, SlotView[]][] {
  const days = new Map<string, SlotView[]>();
  for (const s of slots) days.set(s.day_label, [...(days.get(s.day_label) ?? []), s]);
  return [...days.entries()];
}
