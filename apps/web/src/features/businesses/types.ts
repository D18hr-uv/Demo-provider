export type Business = {
  id: string;
  tenant_id: string;
  workspace_id: string;
  display_name: string;
  legal_name: string | null;
  industry: string;
  country: string;
  timezone: string;
  language: string;
  website: string | null;
  description: string | null;
  sales_objective: string | null;
  sender_name: string | null;
  sender_email: string | null;
  status: "draft" | "active";
  version: number;
  updated_at: string;
};
