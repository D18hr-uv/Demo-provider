/** P11-01 usage and cost dashboard: API types and the month period helpers. */

export type UsageRow = {
  feature: string;
  unit: string;
  provider: string;
  mode: string;
  quantity: number;
  estimated_cost_minor: number;
  customer_charge_minor: number;
};

export type UsageSummary = {
  period: { from: string; to: string; timezone: string };
  currency: string;
  rate_card_version: string;
  rows: UsageRow[];
  totals: { estimated_cost_minor: number; customer_charge_minor: number };
  cost_basis: string;
  computed_at: string;
};

export type RateCard = {
  version: string;
  currency: string;
  rates: { feature: string; unit: string; cost_minor: number; charge_minor: number }[];
};

const MONTH = /^(\d{4})-(0[1-9]|1[0-2])$/;

export function monthRange(month: string): { from: string; to: string } {
  const m = MONTH.exec(month);
  if (!m) throw new Error(`not a month: ${month}`);
  const y = Number(m[1]);
  const mo = Number(m[2]);
  const pad = (n: number) => String(n).padStart(2, "0");
  const next = mo === 12 ? `${y + 1}-01` : `${y}-${pad(mo + 1)}`;
  return { from: `${y}-${pad(mo)}-01T00:00:00Z`, to: `${next}-01T00:00:00Z` };
}

export function thisMonth(now: Date = new Date()): string {
  return now.toISOString().slice(0, 7);
}

export function summaryPath(month: string): string {
  const { from, to } = monthRange(month);
  return `/api/v1/usage/summary?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`;
}
