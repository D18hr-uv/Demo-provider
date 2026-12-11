"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import ui from "@/components/ui/ui.module.css";
import type { Agent } from "@/features/agents/types";
import type { Lead } from "@/features/leads/types";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { canRun } from "./format";
import { RunStatusBadge } from "./RunView";
import type { Run } from "./types";

export function RunPanel({
  tenantId,
  agent,
  role,
}: {
  tenantId: string;
  agent: Agent;
  role: string | undefined;
}) {
  const router = useRouter();
  const runs = useTenantData<Run[]>(tenantId, `/api/v1/agents/${agent.id}/runs`);
  const leads = useTenantData<Lead[]>(tenantId, canRun(role) ? "/api/v1/leads?limit=100" : null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const leadId = new FormData(event.currentTarget).get("lead_id");
    setBusy(true);
    const r = await apiRequest<Run>("POST", `/api/v1/agents/${agent.id}/runs`, {
      tenantId,
      body: { lead_id: leadId },
    });
    setBusy(false);
    if (!r.ok) {
      setError(r.error.message);
      return;
    }
    router.push(`/runs/${r.data.id}`);
  }

  return (
    <section className={ui.card} aria-labelledby="runs-h">
      <h2 id="runs-h" className={ui.h2}>
        Runs
      </h2>
      <p className={ui.hint}>
        A run follows a fixed, repeatable plan for this agent&apos;s role. Every action is checked
        by policy; actions that need approval wait for a person.
      </p>
      {canRun(role) &&
        (agent.status !== "active" ? (
          <p className={ui.muted}>Activate this agent to run it.</p>
        ) : (
          <form className={ui.row} onSubmit={start} aria-label="Run agent">
            <label className={ui.label} htmlFor="run-lead">
              Lead
            </label>
            <select id="run-lead" name="lead_id" className={ui.input} required>
              {leads.result?.ok &&
                leads.result.data.map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.contact.full_name}
                    {l.company ? ` — ${l.company.name}` : ""}
                  </option>
                ))}
            </select>
            <button type="submit" className={ui.button} disabled={busy}>
              Run agent
            </button>
          </form>
        ))}
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
      {runs.result?.ok && runs.result.data.length > 0 ? (
        <ol className={ui.list} data-testid="agent-runs">
          {runs.result.data.map((r) => (
            <li key={r.id} className={ui.row}>
              <Link href={`/runs/${r.id}`}>{r.lead_name ?? "Run"}</Link>
              <RunStatusBadge status={r.status} />
              <span className={ui.spacer} />
              <span className={ui.hint}>{new Date(r.created_at).toLocaleString()}</span>
            </li>
          ))}
        </ol>
      ) : (
        <p className={ui.muted}>No runs yet.</p>
      )}
    </section>
  );
}

export function LeadRuns({ tenantId, leadId }: { tenantId: string; leadId: string }) {
  const runs = useTenantData<Run[]>(tenantId, `/api/v1/agent-runs?lead_id=${leadId}`);
  if (!runs.result?.ok || runs.result.data.length === 0) return null;
  return (
    <section className={ui.card} aria-labelledby="lead-runs-h">
      <h2 id="lead-runs-h" className={ui.h2}>
        Agent runs
      </h2>
      <ol className={ui.list}>
        {runs.result.data.map((r) => (
          <li key={r.id} className={ui.row}>
            <Link href={`/runs/${r.id}`}>{r.agent_name}</Link>
            <RunStatusBadge status={r.status} />
            <span className={ui.spacer} />
            <span className={ui.hint}>{new Date(r.created_at).toLocaleString()}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
