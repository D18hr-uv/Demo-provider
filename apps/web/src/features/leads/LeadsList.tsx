"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import ui from "@/components/ui/ui.module.css";
import { useSession } from "@/features/session/SessionProvider";
import { useTenantData } from "@/lib/api/useTenantData";
import { canImport, canWriteLeads, type Lead, type PipelineStage } from "./types";
import { AddLeadForm } from "./AddLeadForm";
import { RESULT_LABEL } from "@/features/qualification/explain";
import type { Result } from "@/features/qualification/types";

const PAGE = 25;

export function LeadsList() {
  const params = useSearchParams();
  const { activeTenantId, activeMembership } = useSession();
  const source = params.get("source") ?? "";
  const [q, setQ] = useState("");
  const [stage, setStage] = useState("");
  const [result, setResult] = useState("");
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const stages = useTenantData<PipelineStage[]>(activeTenantId, "/api/v1/pipeline/stages");
  const query = new URLSearchParams({
    limit: String(PAGE),
    offset: String(offset),
    ...(q ? { q } : {}),
    ...(stage ? { stage } : {}),
    ...(result ? { result } : {}),
    ...(source ? { source_id: source } : {}),
  }).toString();
  const leads = useTenantData<Lead[]>(activeTenantId, `/api/v1/leads?${query}`);
  const page = leads.result;
  const total = page?.ok ? Number(page.meta.total ?? page.data.length) : 0;

  function onSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setQ(String(form.get("q") ?? "").trim());
    setStage(String(form.get("stage") ?? ""));
    setResult(String(form.get("result") ?? ""));
    setOffset(0);
  }

  if (!activeTenantId) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  }
  const role = activeMembership?.role;
  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div className={ui.row}>
        <div>
          <h1 className={ui.h1}>Leads</h1>
          <p className={ui.muted}>{activeMembership?.tenant_name}</p>
        </div>
        <span className={ui.spacer} />
        <Link className={ui.link} href="/pipeline">
          Pipeline
        </Link>
        {canWriteLeads(role) && (
          <button className={`${ui.button} ${ui.secondary}`} onClick={() => setAdding((a) => !a)}>
            {adding ? "Close" : "Add a lead"}
          </button>
        )}
        {canImport(role) && (
          <Link className={ui.button} href="/leads/import">
            Import CSV
          </Link>
        )}
      </div>
      {adding && (
        <AddLeadForm
          tenantId={activeTenantId}
          onCreated={() => {
            setAdding(false);
            leads.reload();
          }}
        />
      )}
      <form className={`${ui.card} ${ui.row}`} onSubmit={onSearch} aria-label="Search leads">
        <label className={ui.label} htmlFor="lead-q">
          Search
        </label>
        <input id="lead-q" name="q" className={ui.input} placeholder="Name, email or company" />
        <label className={ui.label} htmlFor="lead-stage">
          Stage
        </label>
        <select id="lead-stage" name="stage" className={ui.input} defaultValue="">
          <option value="">All stages</option>
          {stages.result?.ok &&
            stages.result.data.map((s) => (
              <option key={s.code} value={s.code}>
                {s.label}
              </option>
            ))}
        </select>
        <label className={ui.label} htmlFor="lead-result">
          Qualification
        </label>
        <select id="lead-result" name="result" className={ui.input} defaultValue="">
          <option value="">Any</option>
          {(Object.keys(RESULT_LABEL) as Result[]).map((r) => (
            <option key={r} value={r}>
              {RESULT_LABEL[r]}
            </option>
          ))}
          <option value="unscored">Not scored</option>
        </select>
        <button className={ui.button}>Search</button>
      </form>
      {source && (
        <p className={ui.hint}>
          Showing leads from one import. <Link href="/leads">Show all leads</Link>
        </p>
      )}
      <section className={ui.card} aria-label="Lead list" aria-busy={page === null}>
        {page === null ? (
          <p className={ui.muted}>Loading…</p>
        ) : !page.ok ? (
          <p className={ui.alert} role="alert">
            {page.error.message}
          </p>
        ) : page.data.length === 0 ? (
          <p className={ui.muted}>No leads found.</p>
        ) : (
          <>
            <div className={ui.tableWrap}>
              <table className={ui.table}>
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Company</th>
                    <th>Stage</th>
                    <th>Qualification</th>
                    <th>Owner</th>
                    <th>Source</th>
                  </tr>
                </thead>
                <tbody>
                  {page.data.map((lead) => (
                    <tr key={lead.id}>
                      <td>
                        <Link className={ui.link} href={`/leads/${lead.id}`}>
                          {lead.contact.full_name}
                        </Link>
                        <div className={ui.hint}>{lead.contact.email ?? lead.contact.phone}</div>
                      </td>
                      <td>{lead.company?.name ?? "—"}</td>
                      <td>
                        <span className={ui.badge}>{lead.stage.label}</span>
                      </td>
                      <td>
                        {lead.latest_score ? (
                          <>
                            {RESULT_LABEL[lead.latest_score.effective_result]}
                            <div className={ui.hint}>
                              {lead.latest_score.score}/{lead.latest_score.scale} · confidence{" "}
                              {lead.latest_score.confidence.toFixed(2)}
                            </div>
                          </>
                        ) : (
                          <span className={ui.hint}>Not scored</span>
                        )}
                      </td>
                      <td>{lead.owner_name ?? "Unassigned"}</td>
                      <td className={ui.hint}>
                        {lead.source.source_type === "csv_import"
                          ? `CSV, ${lead.source_ref}`
                          : "Added manually"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className={ui.row}>
              <span className={ui.hint}>
                {offset + 1}–{offset + page.data.length} of {total}
              </span>
              <span className={ui.spacer} />
              <button
                className={`${ui.button} ${ui.secondary}`}
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE))}
              >
                Previous
              </button>
              <button
                className={`${ui.button} ${ui.secondary}`}
                disabled={offset + PAGE >= total}
                onClick={() => setOffset(offset + PAGE)}
              >
                Next
              </button>
            </div>
          </>
        )}
      </section>
    </main>
  );
}
