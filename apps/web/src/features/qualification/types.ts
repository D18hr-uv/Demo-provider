export type Result = "qualified" | "needs_research" | "not_qualified" | "excluded";
export type CriterionStatus =
  "matched" | "partial" | "unmatched" | "missing" | "not_configured" | "computed";

export type Evidence = {
  item_id: string;
  fact_key: string;
  value: unknown;
  source_uri: string;
  observed_at: string | null;
  retrieved_at: string | null;
  excerpt: string | null;
  confidence: number;
  status: string;
};

export type Criterion = {
  code: string;
  label: string;
  weight: number;
  sub_score: number;
  points: number;
  status: CriterionStatus;
  explanation: string;
  evidence: Evidence[];
  missing_weight: number;
};

export type Exclusion = {
  field: string;
  op: "in" | "lt" | "gt";
  value: string[] | number;
  reason: string;
  fired: boolean;
  status: "checked" | "unchecked";
  evidence: Evidence | null;
};

export type Override = {
  id: string;
  from_result: Result;
  result: Result;
  reason: string;
  carried_from_score_id: string | null;
  created_by: string | null;
  created_at: string;
};

export type Missing =
  | { criterion: string; facts: string[]; weight_at_stake: string }
  | { exclusion: string; reason: string };

export type Score = {
  id: string;
  lead_id: string;
  score: number;
  scale: number;
  confidence: number;
  result: Result;
  effective_result: Result;
  criteria: Criterion[];
  missing: Missing[];
  reason_codes: string[];
  exclusions: Exclusion[];
  missing_potential: number;
  icp_profile_id: string;
  rule_version: number;
  qualify_threshold: number | null;
  engine_version: string;
  as_of: string;
  input_hash: string;
  evidence_changed: boolean;
  overrides: Override[];
  created_by: string | null;
  created_at: string;
};

export type LatestScore = {
  id: string;
  score: number;
  scale: number;
  confidence: number;
  result: Result;
  effective_result: Result;
  rule_version: number;
  evidence_changed?: boolean | null;
  created_at: string;
};

export type ResearchItem = {
  id: string;
  run_id: string | null;
  fact_key: string;
  value: unknown;
  excerpt: string | null;
  source_class: "crm_record" | "synthetic_web";
  provider: string;
  adapter_version: string;
  source_uri: string;
  observed_at: string | null;
  retrieved_at: string;
  expires_at: string;
  confidence: number;
  extraction_method: string;
  rights_basis: string;
  status: "unverified" | "verified" | "rejected" | "withdrawn";
  reviewed_by: string | null;
  reviewed_at: string | null;
  simulated: boolean;
};

export type ResearchRun = {
  id: string;
  status: "running" | "completed" | "partial" | "failed";
  adapters: {
    name: string;
    version: string;
    status: "completed" | "failed";
    facts: number;
    dropped: number;
    withdrawn: number;
    error_code: string | null;
  }[];
  started_at: string;
  finished_at: string | null;
};

export type Research = { runs: ResearchRun[]; items: ResearchItem[] };

export type Weights = {
  company_fit: number;
  need: number;
  role: number;
  timing: number;
  commercial: number;
  data_confidence: number;
};

export type IcpRules = {
  weights: Weights;
  company_fit: {
    industries: string[];
    countries: string[];
    employee_min: number | null;
    employee_max: number | null;
  };
  role: { title_keywords: string[] };
  need: { keywords: string[] };
  timing: { window_days: number };
  exclusions: { field: string; op: "in" | "lt" | "gt"; value: string[] | number; reason: string }[];
  qualify_threshold: number;
};

export type Icp = {
  id: string;
  business_id: string;
  name: string;
  version: number;
  status: "active" | "archived";
  rules: IcpRules;
  created_by: string | null;
  created_at: string;
};

const MANAGERS = new Set(["owner", "admin", "sales_manager"]);

export function canResearch(role: string | undefined): boolean {
  return MANAGERS.has(role ?? "") || role === "sales_member";
}

export function canOverride(role: string | undefined): boolean {
  return MANAGERS.has(role ?? "");
}

export const canManageIcp = canOverride;
