import type { DemoAction } from "./actions";
import type { SlotView } from "./format";
export type DemoType =
  "software" | "api_sandbox" | "media" | "product_media" | "education" | "services";
export type StepKind = "welcome" | "discovery" | "section" | "qa" | "closing";

export type StepConfig = {
  text?: string;
  prompt?: string;
  asset_id?: string;
  url?: string;
  actions?: DemoAction[];
};
export type Step = { sequence?: number; kind: StepKind; title: string; config: StepConfig };
export type Asset = {
  id: string;
  filename: string;
  media_type: string;
  size_bytes: number;
  checksum: string;
  created_at: string | null;
};
export type Problem = { code: string; field: string; message: string };

export type Access = {
  capacity: number;
  lobby_minutes: number;
  late_join_minutes: number;
  registration: "name" | "name_email";
};
export type Policies = { recording: boolean; transcription: boolean };
export type Fallback = { kind: "none" | "static" | "human"; note: string };
export type Tools = { allowed_domains: string[]; read_only: boolean };

export type Demo = {
  id: string;
  business_id: string;
  business_name: string;
  name: string;
  demo_type: DemoType;
  duration_minutes: number;
  description: string;
  objective: string;
  audience: string;
  locale: string;
  host_agent_id: string | null;
  host_agent_name: string | null;
  disclosure_text: string;
  disclosure: string;
  knowledge_source_ids: string[];
  tools: Tools;
  access: Access;
  policies: Policies;
  fallback: Fallback;
  revision: number;
  status: "draft" | "published" | "archived";
  current_version: number | null;
  has_changes: boolean;
  versions: number[];
  steps: Step[];
  assets: Asset[];
  problems: Problem[];
  updated_at: string | null;
};

export type DemoSummary = Pick<
  Demo,
  | "id"
  | "name"
  | "demo_type"
  | "duration_minutes"
  | "status"
  | "current_version"
  | "has_changes"
  | "business_name"
  | "updated_at"
>;

export type Preview = {
  mode: "PREVIEW";
  notice: string;
  disclosure: string;
  host: { id: string; name: string; version: number } | null;
  steps: Step[];
  knowledge: { id: string; title: string; version: number }[];
  answer: { text: string; sources: string[]; abstained: boolean } | null;
  problems: Problem[];
};

export type SessionStatus =
  | "scheduled"
  | "preparing"
  | "waiting"
  | "live"
  | "degraded"
  | "completed"
  | "cancelled"
  | "no_show"
  | "failed";

export type Invite = {
  id: string;
  role: "attendee" | "observer" | "cohost";
  label: string;
  expires_at: string;
  max_uses: number;
  use_count: number;
  revoked_at: string | null;
  state: "active" | "expired" | "revoked" | "used_up";
};

export type Participant = {
  id: string;
  display_name: string;
  email: string | null;
  role: string;
  joined_at: string;
  left_at: string | null;
};

export type DemoSession = {
  id: string;
  demo_id: string;
  demo_name: string;
  demo_version: number;
  mode: "booking" | "shared";
  status: SessionStatus;
  start_at: string;
  end_at: string;
  timezone: string;
  start_local: string;
  capacity: number;
  lobby_minutes: number;
  late_join_minutes: number;
  provider_mode: string;
  room_note: string | null;
  controller: "ai" | "human";
  host_state: "none" | "claimed" | "connected" | "fallback" | "ended";
  current_step: number;
  end_reason: string | null;
  booking: {
    attendee_name: string;
    attendee_email: string;
    attendee_timezone: string;
    status: string;
    contact_id: string | null;
  } | null;
  invites?: Invite[];
  participants?: Participant[];
};

export type SessionEvent = {
  event_type: string;
  occurred_at: string;
  actor: string;
  data: Record<string, unknown>;
};

export type BookingLinkInfo = {
  id: string;
  url: string;
  active: boolean;
  created_at: string | null;
};

export type Availability = {
  saved: boolean;
  timezone: string;
  weekly: Record<string, string[][]>;
  holidays: string[];
  buffer_minutes: number;
  min_notice_minutes: number;
  booking_window_days: number;
  max_concurrent: number;
};

export type BookingPage = {
  business_name: string;
  demo: { name: string; description: string; objective: string; duration_minutes: number };
  disclosure: string;
  privacy_notice: string;
  recording: boolean;
  timezone: string;
  slots: SlotView[];
};

export type BookingResult = {
  booking_id: string;
  join_url: string;
  session: {
    start_at: string;
    end_at: string;
    timezone: string;
    start_local: string;
    status: string;
  };
};

export type InviteDetails = {
  business_name: string;
  demo: { name: string; description: string; duration_minutes: number };
  start_at: string;
  end_at: string;
  timezone: string;
  start_local: string;
  status: SessionStatus;
  disclosure: string;
  recording: boolean;
  transcription: boolean;
  privacy_notice: string;
  role: string;
  registration: "name" | "name_email";
  lobby_opens_at: string;
  late_join_until: string;
  room_mode: string;
  can_manage_booking: boolean;
  reschedule_slots: SlotView[];
};

export type Lobby = {
  status: SessionStatus;
  message: string;
  start_at: string;
  start_local: string;
  room_mode: string;
  room_note: string | null;
  in_lobby: number;
  you: { display_name: string; role: string; left: boolean };
};
