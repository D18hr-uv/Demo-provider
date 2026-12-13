/** P10 post-demo report: types and plain-language formatting. */

export type Outcome = "interested" | "follow_up" | "not_qualified" | "unknown";

export type ReportQuestion = {
  text: string;
  asked_at: string;
  answer: string | null;
  sources: string[];
  abstained: boolean | null;
  for_presenter: boolean;
};

export type BrowserAction = { action: string; label: string; at?: string };

export type UsageLine = {
  feature: string;
  quantity: number;
  unit: string;
  estimated_cost_minor: number;
  customer_charge_minor: number;
  provider: string;
  mode: string;
};

export type Report = {
  status: string;
  date: string;
  duration_minutes: number;
  participants: { joined: number; attendees: number; observers: number };
  sections: { index: number; title: string; shown_at: string; seconds: number }[];
  browser_actions: BrowserAction[];
  questions: ReportQuestion[];
  unanswered: ReportQuestion[];
  topics: string[];
  objections: ReportQuestion[];
  outcome: Outcome;
  issues: { type: string; at: string; detail: Record<string, unknown> }[];
  usage: {
    events: UsageLine[];
    estimated_cost_minor: number;
    customer_charge_minor: number;
    currency: string;
    rate_card_version: string;
    provider_modes: string[];
  };
  crm: {
    suggested_activity: string;
    suggested_task: { title: string; due_at: string };
    approved: boolean;
  };
};

export type ReportEnvelope = {
  session_id: string;
  report: Report;
  edited: { outcome?: Outcome; summary?: string; follow_up_due?: string } | null;
  edited_by: string | null;
  edited_at: string | null;
  crm_approved_at: string | null;
};

export const OUTCOMES: readonly (readonly [Outcome, string])[] = [
  ["interested", "Interested"],
  ["follow_up", "Needs a follow-up"],
  ["not_qualified", "Not a fit"],
  ["unknown", "Not clear yet"],
];

export function outcomeText(o: Outcome): string {
  return OUTCOMES.find(([k]) => k === o)?.[1] ?? o;
}

export function costText(minor: number, currency: string): string {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency }).format(minor / 100);
}

export function durationText(minutes: number): string {
  if (minutes <= 0) return "Did not start";
  if (minutes === 1) return "1 minute";
  if (minutes < 60) return `${minutes} minutes`;
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

const VERBS: Record<string, string> = {
  open: "Opened",
  click: "Clicked",
  fill: "Typed into",
  inspect: "Pointed at",
};

export function actionSummary(a: Pick<BrowserAction, "action" | "label">): string {
  return `${VERBS[a.action] ?? a.action} ${a.label}`;
}

export const FEATURE_NAMES: Record<string, string> = {
  "demo.session": "Demo session",
  "meeting.participant_minutes": "Participant minutes",
  "ai.answer": "AI answers",
  "browser.action": "Browser actions",
};
