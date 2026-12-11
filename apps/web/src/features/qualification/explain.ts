import type { CriterionStatus, Result, Score, Weights } from "./types";

export const RESULT_LABEL: Record<Result, string> = {
  qualified: "Qualified",
  needs_research: "Needs research",
  not_qualified: "Not qualified",
  excluded: "Excluded",
};

export const FACT_LABEL: Record<string, string> = {
  industry: "Industry",
  employee_count: "Company size",
  country: "Country",
  company_domain: "Company website",
  job_title: "Job title",
  stated_need: "Stated need",
  timing_signal: "Timing signal",
  budget_signal: "Budget signal",
};

const STATUS_TEXT: Record<CriterionStatus, string> = {
  matched: "Matches",
  partial: "Partly matches",
  unmatched: "Does not match",
  missing: "No evidence yet (not counted against)",
  not_configured: "Not used by this ICP",
  computed: "Calculated from the evidence",
};

export function resultLabel(result: Result): string {
  return RESULT_LABEL[result];
}

export function statusText(status: CriterionStatus): string {
  return STATUS_TEXT[status];
}

export function scoreHeadline(s: Score): string {
  return `Score ${s.score}/${s.scale} · Confidence ${s.confidence.toFixed(2)} · Rule version ${s.rule_version}`;
}

function joinWords(words: string[]): string {
  if (words.length <= 1) return words.join("");
  return `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
}

/** Plain-language summary of missing evidence; null when nothing is missing. */
export function missingSummary(s: Score): string | null {
  const facts: string[] = [];
  let points = 0;
  const exclusions: string[] = [];
  for (const m of s.missing) {
    if ("criterion" in m) {
      for (const f of m.facts) facts.push((FACT_LABEL[f] ?? f).toLowerCase());
      points += Number(m.weight_at_stake);
    } else {
      exclusions.push(m.exclusion.replace(/_/g, " "));
    }
  }
  const parts: string[] = [];
  if (facts.length) {
    parts.push(
      `No evidence yet for ${joinWords(facts)}. Up to ${Math.round(points)} points are not counted against this lead.`,
    );
  }
  if (exclusions.length) parts.push(`Exclusion not checked yet: ${exclusions.join(", ")}.`);
  return parts.length ? parts.join(" ") : null;
}

export function formatValue(key: string, value: unknown): string {
  if (key === "employee_count" && typeof value === "number") {
    return `${value.toLocaleString("en-US")} employees`;
  }
  if (key === "budget_signal" && typeof value === "string") {
    return value.charAt(0).toUpperCase() + value.slice(1);
  }
  return String(value);
}

/** Only https evidence is rendered as a link; anything else is shown as text. */
export function evidenceLink(uri: string): string | null {
  return /^https:\/\//i.test(uri) ? uri : null;
}

export function splitList(text: string): string[] {
  return text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

export function weightTotal(w: Weights): number {
  return w.company_fit + w.need + w.role + w.timing + w.commercial + w.data_confidence;
}

export function formatDate(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso.length === 10 ? `${iso}T00:00:00` : iso).toLocaleDateString();
}

/** Human wording for an evidence source URI. */
export function sourceText(uri: string): string {
  if (uri.startsWith("lead-source:")) {
    const ref = uri.split("#")[1] ?? "";
    return ref && ref !== "manual" ? `Lead record, ${ref}` : "Lead record, added manually";
  }
  return uri.replace(/^https:\/\//i, "");
}
