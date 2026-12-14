import Link from "next/link";
import ui from "@/components/ui/ui.module.css";
import { fractionText, type Metric, periodText, valueText } from "./analytics";

/** One number with its definition always one click away (spec "KPIs show definitions/period"). */
export function MetricCard({ m }: { m: Metric }) {
  const fraction = fractionText(m);
  return (
    <div className={ui.stat} data-testid={`metric-${m.key}`}>
      <span className={ui.hint}>{m.label}</span>
      <strong>{valueText(m)}</strong>
      {fraction && <span className={ui.hint}>{fraction}</span>}
      {m.note && <span className={ui.hint}>{m.note}</span>}
      <details>
        <summary>How this is counted</summary>
        <dl className={ui.meta}>
          <dt>Definition</dt>
          <dd>{m.definition}</dd>
          <dt>Period</dt>
          <dd>
            {periodText(m.period)}, {m.timezone}
          </dd>
          <dt>Source</dt>
          <dd>{m.source}</dd>
          <dt>Excluded</dt>
          <dd>{m.excluded}</dd>
          <dt>Kind</dt>
          <dd>{m.kind === "observed" ? "Observed (counted from records)" : "Estimated"}</dd>
          <dt>Computed</dt>
          <dd>{m.computed_at}</dd>
        </dl>
      </details>
      {m.link && (
        <Link className={ui.link} href={m.link}>
          Open the records
        </Link>
      )}
    </div>
  );
}

export function SyntheticBadge({ origin }: { origin: string }) {
  if (origin !== "synthetic_seed") return null;
  return (
    <span className={ui.badgeWarn} data-testid="synthetic-badge">
      Synthetic seed data — not real customers
    </span>
  );
}
