/** P11-07 capability truth matrix and environment status (spec "Feature readiness labels"). */

export type Capability = {
  id: string;
  name: string;
  status: string;
  evidence: string[];
  limitation: string;
  production_target: string;
};

export type StatusData = {
  capabilities: Capability[];
  environment: Record<"api" | "database" | "mailpit" | "livekit" | "sample_product", "up" | "down">;
};

export const LABEL_TEXT: Record<string, string> = {
  LOCAL_REAL: "Real, running on this computer with local data",
  SANDBOX_REAL: "Real provider sandbox, not production",
  LIVE_PRODUCTION: "Production provider (none in this prototype)",
  SIMULATED: "Simulated: nothing is sent to or charged by a real provider",
  PLANNED: "Not built yet",
  DISABLED: "Built but switched off",
};

export const SERVICE_NAMES: Record<string, string> = {
  api: "API",
  database: "Database",
  mailpit: "Local email inbox (Mailpit)",
  livekit: "Meeting server (LiveKit)",
  sample_product: "Sample product",
};

export function tone(status: string): "allow" | "warn" | "muted" {
  if (status === "LOCAL_REAL" || status === "SANDBOX_REAL" || status === "LIVE_PRODUCTION")
    return "allow";
  if (status === "SIMULATED" || status === "DISABLED") return "warn";
  return "muted";
}

export function countByStatus(items: { status: string }[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const i of items) out[i.status] = (out[i.status] ?? 0) + 1;
  return out;
}
