"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { useSession } from "@/features/session/SessionProvider";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { ApprovalCard } from "./ApprovalCard";
import {
  canControl,
  canDecide,
  errorText,
  isFinished,
  isLive,
  reasonText,
  runStatusLabel,
  stepLabel,
} from "./format";
import type { Run, RunStatus } from "./types";

const STATUS_CLASS: Record<RunStatus, string> = {
  queued: ui.badge,
  running: ui.badge,
  waiting_approval: ui.badgeWarn,
  paused: ui.badgeWarn,
  completed: ui.badgeAllow,
  failed: ui.badgeDeny,
  cancelled: ui.badge,
};

export function RunStatusBadge({ status }: { status: RunStatus }) {
  return (
    <span className={STATUS_CLASS[status] ?? ui.badge} data-testid="run-status">
      {runStatusLabel(status)}
    </span>
  );
}

export function RunView() {
  const { id } = useParams<{ id: string }>();
  const { activeTenantId, activeMembership } = useSession();
  const run = useTenantData<Run>(activeTenantId, `/api/v1/agent-runs/${id}`);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const live = run.result?.ok ? isLive(run.result.data.status) : false;
  const { reload } = run;

  useEffect(() => {
    if (!live) return;
    const timer = setInterval(reload, 1500);
    return () => clearInterval(timer);
  }, [live, reload]);

  if (!activeTenantId || run.result === null) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  }
  if (!run.result.ok) {
    return (
      <main className={ui.page}>
        <p className={ui.alert} role="alert">
          {run.result.status === 404
            ? "This run was not found in the current workspace."
            : run.result.error.message}
        </p>
        <Link href="/agents">Back to agents</Link>
      </main>
    );
  }
  const r = run.result.data;
  const role = activeMembership?.role;

  async function control(action: "pause" | "resume" | "cancel") {
    setBusy(true);
    const res = await apiRequest<Run>("POST", `/api/v1/agent-runs/${r.id}/${action}`, {
      tenantId: activeTenantId,
    });
    setBusy(false);
    setError(res.ok ? null : res.error.message);
    reload();
  }

  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div className={ui.row}>
        <h1 className={ui.h1}>Run of {r.agent_name}</h1>
        <RunStatusBadge status={r.status} />
      </div>
      <p className={ui.hint}>
        <Link href={`/agents/${r.agent_id}`}>{r.agent_name}</Link> · agent version {r.agent_version}{" "}
        · prompt {r.prompt_version} · {r.model_version}
        {r.lead_id && (
          <>
            {" · lead "}
            <Link href={`/leads/${r.lead_id}`}>{r.lead_name}</Link>
          </>
        )}
      </p>
      <p>{r.goal}</p>
      {r.status === "paused" && (
        <p className={ui.alert} role="status">
          {r.pause_reason === "emergency_stop"
            ? "Paused by the emergency stop. Resume once the stop is lifted."
            : "Paused by a person."}
        </p>
      )}
      {r.error_code && (
        <p className={ui.alert} role="alert">
          {errorText(r.error_code)}
        </p>
      )}
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
      {canControl(role) && !isFinished(r.status) && (
        <div className={ui.row}>
          {r.status === "paused" ? (
            <button
              type="button"
              className={ui.button}
              disabled={busy}
              onClick={() => void control("resume")}
            >
              Resume
            </button>
          ) : (
            <button
              type="button"
              className={`${ui.button} ${ui.secondary}`}
              disabled={busy}
              onClick={() => void control("pause")}
            >
              Pause
            </button>
          )}
          <button
            type="button"
            className={`${ui.button} ${ui.secondary}`}
            disabled={busy}
            onClick={() => void control("cancel")}
          >
            Cancel run
          </button>
        </div>
      )}
      {r.pending_approval && (
        <section aria-labelledby="pending-h" className={ui.stack}>
          <h2 id="pending-h" className={ui.h2}>
            Waiting for approval
          </h2>
          <ApprovalCard
            tenantId={activeTenantId}
            approval={r.pending_approval}
            canDecide={canDecide(role)}
            onDone={reload}
            showRunLink={false}
          />
        </section>
      )}
      <section className={ui.card} aria-labelledby="timeline-h">
        <h2 id="timeline-h" className={ui.h2}>
          Timeline
        </h2>
        <p className={ui.hint}>
          Every action is checked by policy first. Steps {r.steps_used} of {r.step_budget} used.
        </p>
        {r.steps.length === 0 ? (
          <p className={ui.muted}>Waiting for a worker to start this run…</p>
        ) : (
          <ol className={ui.list} data-testid="run-steps">
            {r.steps.map((s) => (
              <li key={s.seq} className={ui.stack}>
                <div className={ui.row}>
                  <strong>{stepLabel(s)}</strong>
                  {s.tool_name && <code>{s.tool_name}</code>}
                  <span className={ui.spacer} />
                  <span className={ui.hint}>{new Date(s.created_at).toLocaleTimeString()}</span>
                </div>
                <span>{s.summary}</span>
                {Array.isArray(s.data.reason_codes) && s.kind !== "policy" && (
                  <span className={ui.hint}>{reasonText(s.data.reason_codes as string[])}</span>
                )}
                {s.kind === "policy" && Array.isArray(s.data.reason_codes) && (
                  <span className={ui.hint}>{reasonText(s.data.reason_codes as string[])}</span>
                )}
              </li>
            ))}
          </ol>
        )}
      </section>
    </main>
  );
}
