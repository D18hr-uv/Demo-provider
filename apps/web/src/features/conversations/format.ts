import type { Channel, Message } from "./types";

const CHANNEL: Record<string, string> = {
  email: "Email",
  webchat: "Web chat",
  whatsapp: "WhatsApp",
  sms: "SMS",
  linkedin: "LinkedIn",
  voice: "Voice call",
};

export function channelLabel(channel: Channel | string): string {
  return CHANNEL[channel] ?? channel;
}

/** Never hide whether an action is LIVE, SANDBOX, SIMULATED or LOCAL. */
export function modeLabel(mode: string, channel: Channel | string): string {
  if (mode === "LOCAL")
    return channel === "email" ? "LOCAL — Mailpit test inbox" : "LOCAL — website chat";
  if (mode === "SIMULATED") return "SIMULATED — not sent";
  return mode;
}

const STATUS: Record<string, string> = {
  queued: "Queued",
  submitting: "Sending…",
  submitted: "Sent to mail server",
  delivered: "Delivered to local inbox",
  simulated: "Recorded (simulated)",
  received: "Received",
  failed: "Failed",
  cancelled: "Cancelled",
};

export function statusText(status: string): string {
  return STATUS[status] ?? status;
}

const REASON: Record<string, string> = {
  SUPPRESSED: "This person opted out. Nothing will be sent.",
  MISSING_ADDRESS: "This contact has no address for this channel.",
  KILL_SWITCH: "The emergency stop is on: agents cannot send.",
  TAKEN_OVER: "A person took this conversation over, so the AI agent did not send.",
  UNSUPPORTED_CHANNEL: "This channel is not available in the prototype.",
  REPLIED: "Cancelled because the prospect replied.",
  SEND_FAILED: "The mail server could not be reached after several tries.",
  PROVIDER_UNAVAILABLE: "The mail server was unreachable; retrying.",
};

export function reasonText(code: string): string {
  return REASON[code] ?? code;
}

const INTENT: Record<string, string> = {
  opt_out: "Opt-out",
  complaint: "Complaint",
  negative: "Not interested",
  question: "Question",
  positive: "Interested",
  other: "Reply",
};

export function intentText(intent: string | null): string {
  return intent ? (INTENT[intent] ?? intent) : "";
}

export function senderLabel(m: Message): string {
  if (m.sender_type === "agent") return `${m.sender_name ?? "Assistant"} (AI agent)`;
  if (m.sender_type === "human") return m.sender_name ?? "Team member";
  if (m.sender_type === "contact") return "Prospect";
  if (m.sender_type === "visitor") return "Visitor";
  return "System";
}

const CONV_STATUS: Record<string, string> = {
  open: "Open",
  replied: "Replied",
  needs_human: "Needs a person",
  closed: "Closed",
};

export function conversationStatusText(status: string): string {
  return CONV_STATUS[status] ?? status;
}

export function isInFlight(messages: Message[]): boolean {
  return messages.some((m) => m.status === "queued" || m.status === "submitting");
}

const SENDERS = new Set(["owner", "admin", "sales_manager", "sales_member"]);
const SUPPRESSORS = SENDERS;

export function canSend(role: string | undefined): boolean {
  return !!role && SENDERS.has(role);
}

export function canSuppress(role: string | undefined): boolean {
  return !!role && SUPPRESSORS.has(role);
}

export function canConfigureChat(role: string | undefined): boolean {
  return role === "owner" || role === "admin";
}
