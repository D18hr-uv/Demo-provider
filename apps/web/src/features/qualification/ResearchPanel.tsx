"use client";

import { useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { evidenceLink, FACT_LABEL, formatDate, formatValue, sourceText } from "./explain";
import type { Research, ResearchItem, ResearchRun } from "./types";

const ITEM_STATUS: Record<ResearchItem["status"], string> = {
  unverified: "Not reviewed",
  verified: "Verified",
  rejected: "Rejected",
  withdrawn: "No longer found",
};

const RUN_STATUS: Record<ResearchRun["status"], string> = {
  running: "Running",
  completed: "Completed",
  partial: "Partly completed",
  failed: "Failed",
};

function runLine(run: ResearchRun): string {
  const parts = run.adapters.map((a) =>
    a.status === "failed"
      ? `${a.name.replace("_", " ")}: unavailable (no facts taken from it)`
      : `${a.name.replace("_", " ")}: ${a.facts} facts`,
  );
  return `${RUN_STATUS[run.status]} ${formatDate(run.finished_at ?? run.started_at)} — ${parts.join("; ")}`;
}

export function ResearchPanel({
  tenantId,
  leadId,
  canEdit,
  onChanged,
}: {
  tenantId: string;
  leadId: string;
  canEdit: boolean;
  onChanged: () => void;
}) {
  const research = useTenantData<Research>(tenantId, `/api/v1/leads/${leadId}/research`);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setBusy(true);
    const r = await apiRequest<ResearchRun>("POST", `/api/v1/leads/${leadId}/research`, {
      tenantId,
    });
    setBusy(false);
    setError(r.ok ? null : r.error.message);
    research.reload();
    onChanged();
  }

  async function review(item: ResearchItem, status: "verified" | "rejected") {
    setBusy(true);
    const r = await apiRequest<ResearchItem>(
      "PATCH",
      `/api/v1/leads/${leadId}/research/items/${item.id}`,
      { tenantId, body: { status } },
    );
    setBusy(false);
    setError(r.ok ? null : r.error.message);
    research.reload();
    onChanged();
  }

  const data = research.result?.ok ? research.result.data : null;
  const lastRun = data?.runs[0];
  return (
    <section className={ui.card} aria-labelledby="research-h">
      <div className={ui.row}>
        <h2 id="research-h" className={ui.h2}>
          Research evidence
        </h2>
        <span className={ui.spacer} />
        {canEdit && (
          <button className={ui.button} onClick={run} disabled={busy}>
            {data?.runs.length ? "Refresh research" : "Run research"}
          </button>
        )}
      </div>
      <p className={ui.hint}>
        Sources: your lead record, and prepared <strong>SIMULATED</strong> web evidence for the
        local demo. No live websites are contacted.
      </p>
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
      {lastRun && (
        <p className={ui.muted} role="status" data-testid="research-run">
          {runLine(lastRun)}
        </p>
      )}
      {research.result === null ? (
        <p className={ui.muted}>Loading…</p>
      ) : !data || data.items.length === 0 ? (
        <p className={ui.muted}>No research yet.</p>
      ) : (
        <div className={ui.tableWrap}>
          <table className={ui.table} data-testid="research-facts">
            <thead>
              <tr>
                <th>Fact</th>
                <th>Value</th>
                <th>Source</th>
                <th>Evidence date</th>
                <th>Retrieved</th>
                <th>Confidence</th>
                <th>Review</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((item) => {
                const link = evidenceLink(item.source_uri);
                const inactive = item.status === "rejected" || item.status === "withdrawn";
                return (
                  <tr key={item.id} className={inactive ? ui.strike : undefined}>
                    <td>{FACT_LABEL[item.fact_key] ?? item.fact_key}</td>
                    <td>
                      {formatValue(item.fact_key, item.value)}
                      {item.excerpt && <div className={ui.hint}>“{item.excerpt}”</div>}
                    </td>
                    <td>
                      <span className={item.simulated ? ui.badgeWarn : ui.badge}>
                        {item.simulated ? "SIMULATED" : "Your lead record"}
                      </span>
                      <div className={ui.hint}>
                        {link ? (
                          <a
                            className={ui.link}
                            href={link}
                            rel="noreferrer noopener"
                            target="_blank"
                          >
                            {sourceText(link)}
                          </a>
                        ) : (
                          sourceText(item.source_uri)
                        )}
                      </div>
                    </td>
                    <td>{formatDate(item.observed_at)}</td>
                    <td>{formatDate(item.retrieved_at)}</td>
                    <td>{item.confidence.toFixed(2)}</td>
                    <td>
                      <div>{ITEM_STATUS[item.status]}</div>
                      {canEdit && item.status !== "withdrawn" && (
                        <div className={ui.row}>
                          {item.status !== "verified" && (
                            <button
                              className={`${ui.button} ${ui.secondary}`}
                              disabled={busy}
                              onClick={() => review(item, "verified")}
                              aria-label={`Verify ${FACT_LABEL[item.fact_key] ?? item.fact_key}`}
                            >
                              Verify
                            </button>
                          )}
                          {item.status !== "rejected" && (
                            <button
                              className={`${ui.button} ${ui.secondary}`}
                              disabled={busy}
                              onClick={() => review(item, "rejected")}
                              aria-label={`Reject ${FACT_LABEL[item.fact_key] ?? item.fact_key}`}
                            >
                              Reject
                            </button>
                          )}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
