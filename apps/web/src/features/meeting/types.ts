export type StepView = {
  kind: string;
  title: string;
  config: { text?: string; prompt?: string; asset_id?: string; url?: string };
};

export type RoomAccess = {
  url: string;
  token: string;
  room: string;
  identity: string;
  role: "attendee" | "observer" | "cohost";
  expires_at: string;
  provider_mode: string;
  provider_label: string;
  host_state: HostState;
  controller: Controller;
  status: string;
  disclosure: string;
  demo_name: string;
  start_at: string;
  end_at: string;
  steps: StepView[];
};

export type HostState = "none" | "claimed" | "connected" | "fallback" | "ended";
export type Controller = "ai" | "human";

export type RoomState = {
  status: string;
  controller: Controller;
  host_state: HostState;
  current_step: number;
  end_at: string;
};

export type ChatMessage = {
  type: "chat";
  kind: "disclosure" | "answer" | "note";
  text: string;
  name: string;
  question?: string;
  asked_by?: string;
  sources: string[];
  abstained: boolean;
};

export type StageMessage = {
  type: "stage";
  index: number;
  total: number;
  kind: string;
  title: string;
  text: string;
  asset_id?: string | null;
  url?: string | null;
  /** P10 browser demo: what the AI just did, and the screenshot taken after it. */
  caption?: string | null;
  shot_id?: string | null;
};

export type HostMessage = ChatMessage | StageMessage;
