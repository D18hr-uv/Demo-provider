"use client";

import Link from "next/link";
import { useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { useSession } from "@/features/session/SessionProvider";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { canWriteLeads, type Lead, type PipelineStage } from "./types";

const LIMIT = 100;

export function PipelineBoard() {
  const { activeTenantId, activeMembership } = useSession();
  const stages = useTenantData<PipelineStage[]>(activeTenantId, "/api/v1/pipeline/stages");
  const leads = useTenantData<Lead[]>(activeTenantId, `/api/v1/leads?limit=${LIMIT}`);
  const [message, setMessage] = useState<string | null>(null);
  const editable = canWriteLeads(activeMembership?.role);

  async function move(lead: Lead, stage: string) {
    const r = await apiRequest<Lead>("PATCH", `/api/v1/leads/${lead.id}`, {
      tenantId: activeTenantId,
      body: { stage_code: stage },
    });
    setMessage(r.ok ? null : r.error.message);
    leads.reload();
  }

  if (!activeTenantId || stages.result === null || leads.result === null) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  }
  if (!stages.result.ok || !leads.result.ok) {
    return (
      <main className={ui.page}>
        <p className={ui.alert} role="alert">
          The pipeline could not be loaded.
        </p>
      </main>
    );
  }
  const total = Number(leads.result.meta.total ?? leads.result.data.length);
  const all = stages.result.data;
  const loaded = leads.result.data;
  const byStage = (code: string) => loaded.filter((l) => l.stage.code === code);
  return (
    <main className={`${ui.wide} ${ui.stack}`}>
      <div className={ui.row}>
        <div>
          <h1 className={ui.h1}>Pipeline</h1>
          <p className={ui.muted}>{activeMembership?.tenant_name}</p>
        </div>
        <span className={ui.spacer} />
        <Link className={ui.link} href="/leads">
          Lead list
        </Link>
      </div>
      {total > LIMIT && (
        <p className={ui.hint}>
          Showing the {LIMIT} newest of {total} leads. Use the lead list to search the rest.
        </p>
      )}
      {message && (
        <p className={ui.alert} role="alert">
          {message}
        </p>
      )}
      <div className={ui.board}>
        {all.map((stage) => {
          const cards = byStage(stage.code);
          return (
            <section
              key={stage.code}
              className={ui.column}
              aria-label={`${stage.label} (${cards.length})`}
              data-testid={`column-${stage.code}`}
            >
              <h2 className={ui.h3}>
                {stage.label} <span className={ui.hint}>{cards.length}</span>
              </h2>
              {cards.map((lead) => (
                <article key={lead.id} className={ui.leadCard}>
                  <Link className={ui.link} href={`/leads/${lead.id}`}>
                    {lead.contact.full_name}
                  </Link>
                  <div className={ui.hint}>{lead.company?.name ?? "No company"}</div>
                  {editable && (
                    <select
                      className={ui.input}
                      aria-label={`Move ${lead.contact.full_name} to`}
                      value={stage.code}
                      onChange={(e) => move(lead, e.target.value)}
                    >
                      {all.map((s) => (
                        <option key={s.code} value={s.code}>
                          {s.code === stage.code ? `In ${s.label}` : `Move to ${s.label}`}
                        </option>
                      ))}
                    </select>
                  )}
                </article>
              ))}
            </section>
          );
        })}
      </div>
    </main>
  );
}
