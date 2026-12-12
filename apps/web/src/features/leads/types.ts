import type { LatestScore } from "@/features/qualification/types";

export type Stage = { code: string; label: string };
export type PipelineStage = Stage & { id: string; order_no: number; is_terminal: boolean };

export type Lead = {
  id: string;
  business_id: string | null;
  stage: Stage;
  owner_id: string | null;
  owner_name: string | null;
  jurisdiction: string | null;
  contact: {
    id: string;
    full_name: string;
    email: string | null;
    phone: string | null;
    title: string | null;
    country: string | null;
  };
  company: { id: string; name: string; domain: string | null; country: string | null } | null;
  source: {
    id: string;
    source_type: string;
    provider: string;
    collected_at: string;
    provenance: Record<string, unknown>;
  };
  source_ref: string | null;
  latest_score: LatestScore | null;
  suppressed: boolean;
  created_at: string;
  updated_at: string;
};

export type Activity = {
  id: string;
  activity_type: string;
  actor_type: string;
  actor_id: string | null;
  occurred_at: string;
  summary: string;
  details: Record<string, unknown>;
};

export type Member = { user_id: string; display_name: string; role: string };

export type Summary = {
  total: number;
  new: number;
  invalid: number;
  duplicate_existing: number;
  duplicate_in_file: number;
  review: number;
  review_undecided: number;
  review_create?: number;
  created?: number;
  skipped?: number;
  rolled_back?: number;
  kept?: number;
};

export type LeadImport = {
  id: string;
  status: "uploaded" | "previewed" | "committed" | "rolled_back" | "cancelled";
  filename: string;
  business_id: string | null;
  row_count: number;
  headers: string[];
  mapping: Record<string, string>;
  suggested_mapping: Record<string, string>;
  warnings: { code: string; message: string }[];
  summary: Summary;
  sample_rows: Record<string, string>[];
  source_id: string | null;
  created_at: string;
  committed_at: string | null;
};

export type Match = {
  field?: string;
  row_no?: number;
  lead_id?: string | null;
  contact_id?: string;
  reason?: string;
} | null;

export type ImportRow = {
  row_no: number;
  outcome: "new" | "invalid" | "duplicate_existing" | "duplicate_in_file" | "review" | "pending";
  raw: Record<string, string>;
  values: Record<string, string | null>;
  errors: { code: string; field: string; message: string }[];
  match: Match;
  decision: "create" | "skip" | null;
  formula_like: boolean;
  result: string | null;
  lead_id: string | null;
};

export const FIELDS: readonly (readonly [string, string])[] = [
  ["full_name", "Full name"],
  ["first_name", "First name"],
  ["last_name", "Last name"],
  ["email", "Email"],
  ["phone", "Phone"],
  ["title", "Job title"],
  ["company_name", "Company"],
  ["company_domain", "Company website"],
  ["country", "Country"],
  ["notes", "Notes"],
];

export const OUTCOME_LABEL: Record<ImportRow["outcome"], string> = {
  new: "New lead",
  invalid: "Has problems",
  duplicate_existing: "Already in CRM",
  duplicate_in_file: "Repeated in file",
  review: "Possible duplicate",
  pending: "Not checked",
};

export function canImport(role: string | undefined): boolean {
  return role === "owner" || role === "admin" || role === "sales_manager";
}

export function canWriteLeads(role: string | undefined): boolean {
  return canImport(role) || role === "sales_member";
}
