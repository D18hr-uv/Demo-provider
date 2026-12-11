"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import ui from "@/components/ui/ui.module.css";
import { canManage, useSession } from "@/features/session/SessionProvider";
import { useTenantData } from "@/lib/api/useTenantData";
import { RunPanel } from "@/features/orchestration/RunPanel";
import { AgentForm } from "./AgentForm";
import { PolicyTester } from "./PolicyTester";
import { ToolGrants } from "./ToolGrants";
import { roleLabel, type Agent, type AgentVersion } from "./types";

const EVALUATORS = new Set(["owner", "admin", "sales_manager"]);

export function AgentDetail() {
  const { id } = useParams<{ id: string }>();
  const { activeTenantId, activeMembership } = useSession();
  const agent = useTenantData<Agent>(activeTenantId, `/api/v1/agents/${id}`);
  const versions = useTenantData<AgentVersion[]>(activeTenantId, `/api/v1/agents/${id}/versions`);
  const reload = () => {
    agent.reload();
    versions.reload();
  };

  if (!activeTenantId || agent.result === null) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  }
  if (!agent.result.ok) {
    return (
      <main className={ui.page}>
        <p className={ui.alert} role="alert">
          {agent.result.status === 404
            ? "This agent was not found in the current workspace."
            : agent.result.error.message}
        </p>
        <Link href="/agents">Back to agents</Link>
      </main>
    );
  }
  const a = agent.result.data;
  const manage = canManage(activeMembership?.role);
  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div className={ui.row}>
        <h1 className={ui.h1}>{a.name}</h1>
        <span className={ui.badge}>{a.status}</span>
        <span className={ui.hint}>
          {roleLabel(a.role)} · version {a.current_version} · prompt {a.prompt_version}
        </span>
      </div>
      <RunPanel tenantId={activeTenantId} agent={a} role={activeMembership?.role} />
      <AgentForm
        key={`f${a.current_version}`}
        tenantId={activeTenantId}
        agent={a}
        readOnly={!manage}
        onSaved={reload}
      />
      <ToolGrants tenantId={activeTenantId} agent={a} readOnly={!manage} onSaved={reload} />
      {EVALUATORS.has(activeMembership?.role ?? "") && (
        <PolicyTester key={`p${a.current_version}`} tenantId={activeTenantId} agent={a} />
      )}
      <section className={ui.card} aria-labelledby="versions-h">
        <h2 id="versions-h" className={ui.h2}>
          Version history
        </h2>
        <p className={ui.hint}>
          Every change creates a new version. Earlier versions never change.
        </p>
        {versions.result?.ok ? (
          <ol className={ui.list} data-testid="versions">
            {versions.result.data.map((v) => (
              <li key={v.version} className={ui.row}>
                <strong>v{v.version}</strong>
                <span className={ui.hint}>{new Date(v.created_at).toLocaleString()}</span>
                <span className={ui.spacer} />
                <span className={ui.hint}>
                  {String(v.config.status)} · {String(v.config.autonomy_preset)} · tools:{" "}
                  {(v.config.grants ?? []).map((g) => g.tool_name).join(", ") || "none"}
                </span>
              </li>
            ))}
          </ol>
        ) : (
          <p className={ui.muted}>Loading…</p>
        )}
      </section>
    </main>
  );
}
