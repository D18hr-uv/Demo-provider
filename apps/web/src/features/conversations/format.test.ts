import { describe, expect, it } from "vitest";
import {
  canSend,
  canSuppress,
  channelLabel,
  conversationStatusText,
  intentText,
  isInFlight,
  modeLabel,
  reasonText,
  senderLabel,
  statusText,
} from "./format";
import type { Message } from "./types";

const msg = (over: Partial<Message>): Message => ({
  id: "m1",
  conversation_id: "c1",
  direction: "out",
  sender_type: "human",
  sender_id: null,
  sender_name: null,
  run_id: null,
  subject: null,
  body: "Hi",
  status: "queued",
  provider_mode: "LOCAL",
  provider_ref: null,
  error_code: null,
  intent: null,
  policy: {},
  created_at: "2026-12-13T10:00:00Z",
  sent_at: null,
  delivered_at: null,
  ...over,
});

describe("conversation labels", () => {
  it("never hides the provider mode", () => {
    expect(modeLabel("LOCAL", "email")).toBe("LOCAL — Mailpit test inbox");
    expect(modeLabel("LOCAL", "webchat")).toBe("LOCAL — website chat");
    expect(modeLabel("SIMULATED", "whatsapp")).toBe("SIMULATED — not sent");
    expect(modeLabel("LIVE", "email")).toBe("LIVE");
  });

  it("distinguishes queued, submitted and delivered", () => {
    expect(statusText("queued")).toBe("Queued");
    expect(statusText("submitted")).toBe("Sent to mail server");
    expect(statusText("delivered")).toBe("Delivered to local inbox");
    expect(statusText("simulated")).toBe("Recorded (simulated)");
    expect(statusText("cancelled")).toBe("Cancelled");
    expect(statusText("received")).toBe("Received");
    expect(statusText("weird")).toBe("weird");
  });

  it("explains blocked sends in plain words", () => {
    expect(reasonText("SUPPRESSED")).toBe("This person opted out. Nothing will be sent.");
    expect(reasonText("MISSING_ADDRESS")).toBe("This contact has no address for this channel.");
    expect(reasonText("REPLIED")).toBe("Cancelled because the prospect replied.");
    expect(reasonText("TAKEN_OVER")).toBe(
      "A person took this conversation over, so the AI agent did not send.",
    );
    expect(reasonText("X_CODE")).toBe("X_CODE");
  });

  it("labels channels, intents, senders and conversation states", () => {
    expect(channelLabel("linkedin")).toBe("LinkedIn");
    expect(channelLabel("voice")).toBe("Voice call");
    expect(intentText("opt_out")).toBe("Opt-out");
    expect(intentText(null)).toBe("");
    expect(senderLabel(msg({ sender_type: "agent", sender_name: "Ava" }))).toBe("Ava (AI agent)");
    expect(senderLabel(msg({ sender_type: "human", sender_name: "Priya" }))).toBe("Priya");
    expect(senderLabel(msg({ sender_type: "contact" }))).toBe("Prospect");
    expect(senderLabel(msg({ sender_type: "visitor" }))).toBe("Visitor");
    expect(conversationStatusText("needs_human")).toBe("Needs a person");
  });

  it("polls only while a send is in flight", () => {
    expect(isInFlight([msg({ status: "queued" })])).toBe(true);
    expect(isInFlight([msg({ status: "submitting" })])).toBe(true);
    expect(isInFlight([msg({ status: "delivered" })])).toBe(false);
  });

  it("gates sending and opt-out recording by role", () => {
    expect(canSend("sales_member")).toBe(true);
    expect(canSend("analyst")).toBe(false);
    expect(canSuppress("sales_manager")).toBe(true);
    expect(canSuppress("sales_member")).toBe(true);
    expect(canSuppress("analyst")).toBe(false);
    expect(canSuppress(undefined)).toBe(false);
  });
});
