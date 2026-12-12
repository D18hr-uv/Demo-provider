export type Channel = "email" | "webchat" | "whatsapp" | "sms" | "linkedin" | "voice";

export type Conversation = {
  id: string;
  channel: Channel;
  provider_mode: string;
  status: string;
  handling: "agent" | "human";
  subject: string | null;
  lead_id: string | null;
  contact_id: string | null;
  contact_name: string | null;
  recipient: string | null;
  suppressed: boolean;
  business_id: string | null;
  visitor_label: string | null;
  visitor_email: string | null;
  last_message_at: string | null;
  last_message_preview: string | null;
  created_at: string;
};

export type Message = {
  id: string;
  conversation_id: string;
  direction: "in" | "out";
  sender_type: "human" | "agent" | "contact" | "visitor" | "system";
  sender_id: string | null;
  sender_name: string | null;
  run_id: string | null;
  subject: string | null;
  body: string;
  status: string;
  provider_mode: string;
  provider_ref: string | null;
  error_code: string | null;
  intent: string | null;
  policy: { outcome?: string; reason_codes?: string[]; policy_version?: string };
  created_at: string;
  sent_at: string | null;
  delivered_at: string | null;
};

export type Preview = {
  channel: Channel;
  provider_mode: string;
  to: string | null;
  subject: string | null;
  text: string;
  policy: { outcome: string; reason_codes: string[]; policy_version: string };
};

export type Draft = { subject: string | null; body: string };

export type ChatWidgetSettings = {
  enabled: boolean;
  widget_key: string | null;
  retention_days: number;
  public_path: string | null;
};
