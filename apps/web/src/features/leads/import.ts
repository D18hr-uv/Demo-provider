import type { Match, Summary } from "./types";

/** Client-side mapping check (the API re-checks): a name column, no column used twice. */
export function mappingProblems(mapping: Record<string, string>): string[] {
  const problems: string[] = [];
  const used = Object.values(mapping).filter(Boolean);
  if (!mapping.full_name && !mapping.first_name) problems.push("Choose the column with the name.");
  for (const column of new Set(used)) {
    if (used.filter((c) => c === column).length > 1)
      problems.push(`The column "${column}" is used for more than one field.`);
  }
  return problems;
}

export function cleanMapping(mapping: Record<string, string>): Record<string, string> {
  return Object.fromEntries(Object.entries(mapping).filter(([, column]) => column));
}

export function describeMatch(match: Match): string {
  if (!match) return "";
  const where = match.row_no ? `row ${match.row_no}` : "an existing lead";
  if (match.reason === "SAME_NAME_AND_COMPANY") return `Same name and company as ${where}`;
  return `Same ${match.field ?? "details"} as ${where}`;
}

export function importAction(summary: Summary): { creates: number; blocked: string | null } {
  const creates = summary.new + (summary.review_create ?? 0);
  if (summary.review_undecided > 0) {
    const n = summary.review_undecided;
    return { creates, blocked: `Decide on ${n} possible duplicate${n === 1 ? "" : "s"} first.` };
  }
  if (creates === 0) return { creates, blocked: "There are no new leads to import." };
  return { creates, blocked: null };
}

export function pageLabel(offset: number, shown: number, total: number): string {
  if (total === 0 || shown === 0) return "No rows";
  return `Rows ${offset + 1}–${offset + shown} of ${total}`;
}
