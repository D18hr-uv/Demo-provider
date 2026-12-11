export type RunStatus =
  "queued" | "running" | "waiting_approval" | "paused" | "completed" | "failed" | "cancelled";

export type Step = {
  seq: number;
  kind: string;
  tool_name: string | null;
  summary: string;
  data: Record<string, unknown>;
  decision_id: string | null;
  created_at: string;
};

export type Approval = {
  id: string;
  run_id: string;
  run_status: RunStatus | null;
  agent_id: string | null;
  agent_name: string;
  agent_version: number | null;
  lead_id: string | null;
  lead_name: string | null;
  tool_name: string;
  tool_description: string | null;
  risk_class: string | null;
  provider_mode: string;
  input: Record<string, unknown>;
  revisable: string[];
  payload_hash: string;
  policy: { outcome: string; reason_codes: string[]; policy_version: string };
  decision_id: string | null;
  status: string;
  requested_at: string;
  expires_at: string;
  decided_by: string | null;
  decided_at: string | null;
  reason: string | null;
  supersedes_id: string | null;
};

export type Run = {
  id: string;
  agent_id: string;
  agent_name: string;
  agent_version: number;
  prompt_version: string;
  model_version: string;
  lead_id: string | null;
  lead_name: string | null;
  goal: string;
  status: RunStatus;
  cursor: number;
  step_budget: number;
  steps_used: number;
  error_code: string | null;
  pause_reason: string | null;
  created_at: string;
  started_at: string | null;
  ended_at: string | null;
  steps: Step[];
  pending_approval: Approval | null;
};

export type StopState = {
  active: boolean;
  reason: string | null;
  changed_by: string | null;
  changed_at: string | null;
  history: { active: boolean; reason: string; actor_id: string | null; at: string }[];
};
