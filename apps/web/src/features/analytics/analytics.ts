/** P11-02 analytics: every metric carries its own definition (spec "Chart and analytics"). */

export type Category = "activity" | "engagement" | "funnel" | "outcome" | "cost";

export type Metric = {
  key: string;
  label: string;
  category: Category;
  value: number | null;
  unit: "count" | "percent" | "minutes";
  numerator: number | null;
  denominator: number | null;
  definition: string;
  period: { from: string; to: string } | string;
  timezone: string;
  source: string;
  excluded: string;
  kind: "observed" | "estimated";
  computed_at: string;
  note: string | null;
  link: string | null;
};

export type MetricSet = { period: { from: string; to: string }; metrics: Metric[] };
export type Overview = MetricSet & { data_origin: "user" | "synthetic_seed" };

export const CATEGORY_NAMES: Record<Category, string> = {
  activity: "Activity",
  engagement: "Engagement",
  funnel: "Funnel",
  outcome: "Outcomes",
  cost: "Cost",
};

const ORDER: Category[] = ["activity", "engagement", "funnel", "outcome", "cost"];

export function valueText(m: Metric): string {
  if (m.value === null) return "No data";
  if (m.unit === "percent") return `${m.value.toFixed(1)}%`;
  if (m.unit === "minutes") return `${m.value} min`;
  return String(m.value);
}

export function fractionText(m: Metric): string | null {
  if (m.unit !== "percent" || m.numerator === null || m.denominator === null) return null;
  return `${m.numerator} of ${m.denominator}`;
}

export function periodText(p: Metric["period"]): string {
  if (typeof p === "string") return p;
  return `${p.from.slice(0, 10)} to ${p.to.slice(0, 10)} (end excluded)`;
}

export function byCategory(metrics: Metric[]): [Category, Metric[]][] {
  return ORDER.map(
    (c) => [c, metrics.filter((m) => m.category === c)] as [Category, Metric[]],
  ).filter(([, ms]) => ms.length > 0);
}
