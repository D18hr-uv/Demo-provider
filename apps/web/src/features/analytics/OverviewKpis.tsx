"use client";

import Link from "next/link";
import ui from "@/components/ui/ui.module.css";
import { useTenantData } from "@/lib/api/useTenantData";
import type { Overview } from "./analytics";
import { MetricCard, SyntheticBadge } from "./MetricCard";

/** Workspace overview KPIs (spec wireframe 1): Leads, Qualified, Meetings, Demo completion. */
export function OverviewKpis({ tenantId }: { tenantId: string }) {
  const data = useTenantData<Overview>(tenantId, "/api/v1/analytics/overview");
  if (!data.result) return <p>Loading the overview…</p>;
  if (!data.result.ok) {
    if (data.result.status === 403) return null; // this role does not see analytics
    return <p role="alert">{data.result.error.message}</p>;
  }
  const o = data.result.data;
  return (
    <section className={`${ui.card} ${ui.stack}`} aria-label="Overview">
      <h2>This month</h2>
      <SyntheticBadge origin={o.data_origin} />
      <div className={ui.stats}>
        {o.metrics.map((m) => (
          <MetricCard key={m.key} m={m} />
        ))}
      </div>
      <p>
        <Link className={ui.link} href="/analytics">
          All analytics
        </Link>{" "}
        ·{" "}
        <Link className={ui.link} href="/usage">
          Usage and cost
        </Link>{" "}
        ·{" "}
        <Link className={ui.link} href="/status">
          What is real in this prototype
        </Link>
      </p>
    </section>
  );
}
