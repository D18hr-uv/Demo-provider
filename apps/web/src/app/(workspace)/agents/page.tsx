"use client";

import Link from "next/link";
import ui from "@/components/ui/ui.module.css";
import { roleLabel, type Agent } from "@/features/agents/types";
import { EmergencyStopControl } from "@/features/orchestration/EmergencyStop";
import { canManage, useSession } from "@/features/session/SessionProvider";
import { useTenantData } from "@/lib/api/useTenantData";

export default function AgentListPage() {
  const { activeTenantId, activeMembership } = useSession();
  const { result } = useTenantData<Agent[]>(activeTenantId, "/api/v1/agents");

  if (!activeTenantId) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>
          Create a workspace on the <Link href="/dashboard">dashboard</Link> first.
        </p>
      </main>
    );
  }
  return (
    <main className={ui.page}>
      <div className={ui.row}>
        <div>
          <h1 className={ui.h1}>AI agents</h1>
          <p className={ui.muted}>{activeMembership?.tenant_name}</p>
        </div>
        <span className={ui.spacer} />
        <EmergencyStopControl tenantId={activeTenantId} role={activeMembership?.role} />
        {canManage(activeMembership?.role) && (
          <Link className={ui.button} href="/agents/new">
            New agent
          </Link>
        )}
      </div>
      <section className={ui.card} aria-busy={result === null}>
        {result === null ? (
          <p className={ui.muted}>Loading…</p>
        ) : !result.ok ? (
          <p className={ui.alert} role="alert">
            {result.error.message}
          </p>
        ) : result.data.length === 0 ? (
          <p className={ui.muted}>No agents yet.</p>
        ) : (
          <ul className={ui.list}>
            {result.data.map((a) => (
              <li key={a.id} className={ui.row}>
                <Link className={ui.link} href={`/agents/${a.id}`}>
                  {a.name}
                </Link>
                <span className={ui.hint}>
                  {roleLabel(a.role)} · {a.autonomy_preset} · {a.grants.length} tool
                  {a.grants.length === 1 ? "" : "s"}
                </span>
                <span className={ui.spacer} />
                <span className={ui.badge}>{a.status}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
