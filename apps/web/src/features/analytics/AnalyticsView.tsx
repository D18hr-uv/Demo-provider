"use client";

import { useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { useSession } from "@/features/session/SessionProvider";
import { monthRange, thisMonth } from "@/features/usage/usage";
import { useTenantData } from "@/lib/api/useTenantData";
import { byCategory, CATEGORY_NAMES, type MetricSet, type Overview } from "./analytics";
import { MetricCard, SyntheticBadge } from "./MetricCard";

function query(month: string): string | null {
  try {
    const { from, to } = monthRange(month);
    return `from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`;
  } catch {
    return null;
  }
}

function Section({
  title,
  set,
}: {
  title: string;
  set: ReturnType<typeof useTenantData<MetricSet>>;
}) {
  return (
    <section className={ui.card} aria-label={title}>
      <h2>{title}</h2>
      {!set.result ? (
        <p>Loading…</p>
      ) : !set.result.ok ? (
        <p role="alert">{set.result.error.message}</p>
      ) : (
        byCategory(set.result.data.metrics).map(([cat, ms]) => (
          <div key={cat} className={ui.stack}>
            <h3>{CATEGORY_NAMES[cat]}</h3>
            <div className={ui.stats}>
              {ms.map((m) => (
                <MetricCard key={m.key} m={m} />
              ))}
            </div>
          </div>
        ))
      )}
    </section>
  );
}

export function AnalyticsView() {
  const { activeTenantId } = useSession();
  const [month, setMonth] = useState(thisMonth());
  const q = query(month);
  const funnel = useTenantData<MetricSet>(
    activeTenantId,
    q && `/api/v1/analytics/sales-funnel?${q}`,
  );
  const demos = useTenantData<MetricSet>(activeTenantId, q && `/api/v1/analytics/demos?${q}`);
  const overview = useTenantData<Overview>(activeTenantId, "/api/v1/analytics/overview");
  const origin = overview.result?.ok ? overview.result.data.data_origin : "user";
  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <h1 className={ui.h1}>Analytics</h1>
      <p className={ui.muted}>
        Counted from this workspace&apos;s records when you open the page. Activity, engagement,
        funnel and outcomes are kept apart; none of these is revenue.
      </p>
      <SyntheticBadge origin={origin} />
      <label className={ui.field}>
        <span className={ui.label}>Month (UTC)</span>
        <input
          className={ui.input}
          type="month"
          value={month}
          onChange={(e) => setMonth(e.target.value)}
        />
      </label>
      {!q && <p role="alert">Pick a month.</p>}
      <Section title="Sales funnel" set={funnel} />
      <Section title="Demos" set={demos} />
    </main>
  );
}
