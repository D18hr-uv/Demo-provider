export const AGENT_ROLES = [
  ["research", "Research"],
  ["qualification", "Qualification"],
  ["sales_strategy", "Sales strategy"],
  ["outreach", "Outreach"],
  ["conversation", "Conversation"],
  ["scheduling", "Scheduling"],
  ["demo_host", "Demo host"],
  ["follow_up", "Follow-up"],
  ["crm_assistant", "CRM assistant"],
  ["generalist", "Generalist"],
] as const;

export const PRESETS = [
  ["assistant", "Assistant — drafts and recommends; a person acts"],
  ["supervised", "Supervised — routine internal actions; external ones need approval"],
  ["autonomous", "Autonomous — acts within hard limits"],
  ["advanced", "Advanced — multi-specialist, within granted tools"],
] as const;

export type Grant = { tool_name: string; scopes: string[]; limits: Record<string, unknown> };

export type Agent = {
  id: string;
  business_id: string | null;
  name: string;
  role: string;
  objective: string;
  language: string;
  tone: string | null;
  disclosure: string;
  autonomy_preset: string;
  knowledge_scope: string[];
  status: "draft" | "active" | "paused";
  prompt_version: string;
  current_version: number;
  grants: Grant[];
  updated_at: string;
};

export type Tool = {
  name: string;
  version: string;
  description: string;
  risk_class: "read_only" | "internal_write" | "external_side_effect";
  side_effect: boolean;
  scopes: string[];
  provider_modes: string[];
};

export type AgentVersion = {
  version: number;
  config: Record<string, unknown> & { grants?: Grant[] };
  prompt_version: string;
  created_at: string;
};

export type Decision = {
  decision_id: string;
  outcome: "ALLOW" | "DENY" | "REQUIRE_APPROVAL";
  reason_codes: string[];
  policy_version: string;
  inputs_hash: string;
  agent_version: number;
};

export const RISK_LABEL: Record<Tool["risk_class"], string> = {
  read_only: "Read-only",
  internal_write: "Internal write",
  external_side_effect: "External side effect",
};

export function roleLabel(role: string): string {
  return AGENT_ROLES.find(([v]) => v === role)?.[1] ?? role;
}
