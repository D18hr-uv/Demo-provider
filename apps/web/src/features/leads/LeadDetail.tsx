"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { useSession } from "@/features/session/SessionProvider";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { LeadConversations } from "@/features/conversations/LeadConversations";
import { LeadRuns } from "@/features/orchestration/RunPanel";
import { LeadTasks } from "./LeadTasks";
import { QualificationPanel } from "@/features/qualification/QualificationPanel";
import { ResearchPanel } from "@/features/qualification/ResearchPanel";
import { canOverride, canResearch } from "@/features/qualification/types";
import { canWriteLeads, type Activity, type Lead, type Member, type PipelineStage } from "./types";

function provenance(lead: Lead): string {
  const p = lead.source.provenance;
  const when = new Date(lead.source.collected_at).toLocaleDateString();
  if (lead.source.source_type === "csv_import")
    return `Imported from ${String(p.filename)} (${lead.source_ref}) on ${when}`;
  return `Added manually on ${when}`;
}

export function LeadDetail() {
  const { id } = useParams<{ id: string }>();
  const { activeTenantId, activeMembership } = useSession();
  const lead = useTenantData<Lead>(activeTenantId, `/api/v1/leads/${id}`);
  const timeline = useTenantData<Activity[]>(activeTenantId, `/api/v1/leads/${id}/timeline`);
  const stages = useTenantData<PipelineStage[]>(activeTenantId, "/api/v1/pipeline/stages");
  const members = useTenantData<Member[]>(activeTenantId, "/api/v1/members");
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (!activeTenantId || lead.result === null) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  }
  if (!lead.result.ok) {
    return (
      <main className={ui.page}>
        <p className={ui.alert} role="alert">
          {lead.result.status === 404
            ? "This lead was not found in the current workspace."
            : lead.result.error.message}
        </p>
        <Link href="/leads">Back to leads</Link>
      </main>
    );
  }
  const l = lead.result.data;
  function refresh() {
    lead.reload();
    timeline.reload();
  }
  const editable = canWriteLeads(activeMembership?.role);

  async function update(body: Record<string, string | null>) {
    setBusy(true);
    const r = await apiRequest<Lead>("PATCH", `/api/v1/leads/${l.id}`, {
      tenantId: activeTenantId,
      body,
    });
    setBusy(false);
    setMessage(r.ok ? null : r.error.message);
    lead.reload();
    timeline.reload();
  }

  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div className={ui.row}>
        <div>
          <h1 className={ui.h1}>{l.contact.full_name}</h1>
          <p className={ui.muted}>
            {[l.contact.title, l.company?.name].filter(Boolean).join(" · ") || "No company"}
          </p>
        </div>
        <span className={ui.spacer} />
        {l.suppressed && <span className={`${ui.badge} ${ui.badgeDeny}`}>Opted out</span>}
        <span className={ui.badge} data-testid="lead-stage">
          {l.stage.label}
        </span>
      </div>
      {message && (
        <p className={ui.alert} role="alert">
          {message}
        </p>
      )}
      <section className={ui.card} aria-labelledby="profile-h">
        <h2 id="profile-h" className={ui.h2}>
          Profile
        </h2>
        <dl className={ui.meta}>
          <dt>Email</dt>
          <dd>{l.contact.email ?? "—"}</dd>
          <dt>Phone</dt>
          <dd>{l.contact.phone ?? "—"}</dd>
          <dt>Country</dt>
          <dd>{l.contact.country ?? "—"}</dd>
          <dt>Company</dt>
          <dd>
            {l.company
              ? `${l.company.name}${l.company.domain ? ` (${l.company.domain})` : ""}`
              : "—"}
          </dd>
          <dt>Source</dt>
          <dd data-testid="lead-source">{provenance(l)}</dd>
        </dl>
        <div className={ui.grid2}>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="lead-stage-select">
              Stage
            </label>
            <select
              id="lead-stage-select"
              className={ui.input}
              value={l.stage.code}
              disabled={!editable || busy}
              onChange={(e) => update({ stage_code: e.target.value })}
            >
              {stages.result?.ok &&
                stages.result.data.map((s) => (
                  <option key={s.code} value={s.code}>
                    {s.label}
                  </option>
                ))}
            </select>
          </div>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="lead-owner-select">
              Owner
            </label>
            <select
              id="lead-owner-select"
              className={ui.input}
              value={l.owner_id ?? ""}
              disabled={!editable || busy}
              onChange={(e) => update({ owner_id: e.target.value || null })}
            >
              <option value="">Unassigned</option>
              {members.result?.ok &&
                members.result.data.map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.display_name}
                  </option>
                ))}
            </select>
          </div>
        </div>
      </section>
      <QualificationPanel
        tenantId={activeTenantId}
        leadId={l.id}
        canQualify={canResearch(activeMembership?.role)}
        canOverride={canOverride(activeMembership?.role)}
        onChanged={refresh}
      />
      <ResearchPanel
        tenantId={activeTenantId}
        leadId={l.id}
        canEdit={canResearch(activeMembership?.role)}
        onChanged={refresh}
      />
      <LeadConversations
        tenantId={activeTenantId}
        leadId={l.id}
        role={activeMembership?.role}
        suppressed={l.suppressed}
        onChange={refresh}
      />
      <LeadRuns tenantId={activeTenantId} leadId={l.id} />
      <LeadTasks tenantId={activeTenantId} leadId={l.id} />
      <section className={ui.card} aria-labelledby="timeline-h">
        <h2 id="timeline-h" className={ui.h2}>
          Timeline
        </h2>
        {timeline.result?.ok && timeline.result.data.length > 0 ? (
          <ol className={ui.list} data-testid="timeline">
            {timeline.result.data.map((a) => (
              <li key={a.id} className={ui.row}>
                <span>{a.summary}</span>
                <span className={ui.spacer} />
                <time className={ui.hint} dateTime={a.occurred_at}>
                  {new Date(a.occurred_at).toLocaleString()}
                </time>
              </li>
            ))}
          </ol>
        ) : (
          <p className={ui.muted}>No activity yet.</p>
        )}
      </section>
    </main>
  );
}
