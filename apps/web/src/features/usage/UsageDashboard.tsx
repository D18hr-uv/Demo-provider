"use client";

import { useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { costText, FEATURE_NAMES } from "@/features/demos/report";
import { useSession } from "@/features/session/SessionProvider";
import { ModeBadge } from "@/features/status/ModeBadge";
import { useTenantData } from "@/lib/api/useTenantData";
import { type RateCard, summaryPath, thisMonth, type UsageSummary } from "./usage";

function featureName(f: string): string {
  return FEATURE_NAMES[f] ?? f;
}

function SummaryTable({ s }: { s: UsageSummary }) {
  return (
    <div className={ui.tableWrap}>
      <table className={ui.table} data-testid="usage-table">
        <caption className={ui.hint}>
          {s.cost_basis}. Rate card {s.rate_card_version}. Computed {s.computed_at}.
        </caption>
        <thead>
          <tr>
            <th scope="col">Feature</th>
            <th scope="col">Provider</th>
            <th scope="col">Mode</th>
            <th scope="col">Quantity</th>
            <th scope="col">Provider cost</th>
            <th scope="col">Customer charge</th>
          </tr>
        </thead>
        <tbody>
          {s.rows.map((r) => (
            <tr key={`${r.feature}|${r.provider}|${r.mode}`}>
              <td>{featureName(r.feature)}</td>
              <td>{r.provider}</td>
              <td>
                <ModeBadge mode={r.mode} />
              </td>
              <td>
                {r.quantity} {r.unit}
                {r.quantity === 1 ? "" : "s"}
              </td>
              <td>{costText(r.estimated_cost_minor, s.currency)}</td>
              <td>{costText(r.customer_charge_minor, s.currency)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row" colSpan={4}>
              Total
            </th>
            <td>{costText(s.totals.estimated_cost_minor, s.currency)}</td>
            <td data-testid="usage-total">
              {costText(s.totals.customer_charge_minor, s.currency)}
            </td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

function RateTable({ c }: { c: RateCard }) {
  return (
    <div className={ui.tableWrap}>
      <table className={ui.table}>
        <caption className={ui.hint}>Version {c.version} — prototype prices, not a quote.</caption>
        <thead>
          <tr>
            <th scope="col">Feature</th>
            <th scope="col">Unit</th>
            <th scope="col">Provider cost per unit</th>
            <th scope="col">Charge per unit</th>
          </tr>
        </thead>
        <tbody>
          {c.rates.map((r) => (
            <tr key={r.feature}>
              <td>{featureName(r.feature)}</td>
              <td>{r.unit}</td>
              <td>{costText(r.cost_minor, c.currency)}</td>
              <td>{costText(r.charge_minor, c.currency)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function UsageDashboard() {
  const { activeTenantId } = useSession();
  const [month, setMonth] = useState(thisMonth());
  let path: string | null = null;
  try {
    path = summaryPath(month);
  } catch {
    path = null;
  }
  const summary = useTenantData<UsageSummary>(activeTenantId, path);
  const card = useTenantData<RateCard>(activeTenantId, "/api/v1/usage/rate-card");

  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <h1 className={ui.h1}>Usage and cost</h1>
      <p className={ui.muted}>
        What this workspace used, priced with the prototype rate card. Local services cost nothing
        to run; the customer charge shows what a plan would bill.
      </p>
      <label className={ui.field}>
        <span className={ui.label}>Month (UTC)</span>
        <input
          className={ui.input}
          type="month"
          value={month}
          onChange={(e) => setMonth(e.target.value)}
        />
      </label>

      <section className={ui.card} aria-labelledby="usage-period">
        <h2 id="usage-period">Usage in {month}</h2>
        {!path ? (
          <p role="alert">Pick a month.</p>
        ) : !summary.result ? (
          <p>Loading usage…</p>
        ) : !summary.result.ok ? (
          <p role="alert">{summary.result.error.message}</p>
        ) : summary.result.data.rows.length === 0 ? (
          <p className={ui.hint} data-testid="usage-empty">
            Nothing was used in this month.
          </p>
        ) : (
          <SummaryTable s={summary.result.data} />
        )}
      </section>

      <section className={ui.card} aria-labelledby="rate-card">
        <h2 id="rate-card">Rate card</h2>
        {!card.result ? (
          <p>Loading the rate card…</p>
        ) : !card.result.ok ? (
          <p role="alert">{card.result.error.message}</p>
        ) : (
          <RateTable c={card.result.data} />
        )}
      </section>
    </main>
  );
}
