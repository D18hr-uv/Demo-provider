"use client";

import Link from "next/link";
import ui from "@/components/ui/ui.module.css";
import { useTenantData } from "@/lib/api/useTenantData";

type FollowUpTask = {
  id: string;
  title: string;
  due_at: string;
  status: "open" | "done";
  source_type: string;
  source_ref: string;
};

/** P10-07 follow-ups a person approved from a demo report. */
export function LeadTasks({ tenantId, leadId }: { tenantId: string | null; leadId: string }) {
  const tasks = useTenantData<FollowUpTask[]>(tenantId, `/api/v1/leads/${leadId}/tasks`);
  return (
    <section className={ui.card} aria-labelledby="tasks-h">
      <h2 id="tasks-h" className={ui.h2}>
        Follow-up tasks
      </h2>
      {tasks.result?.ok && tasks.result.data.length > 0 ? (
        <ul className={ui.list} data-testid="lead-tasks">
          {tasks.result.data.map((t) => (
            <li key={t.id} className={ui.row}>
              <span>{t.title}</span>
              {t.source_type === "demo_session" && (
                <Link className={ui.link} href={`/demo-sessions/${t.source_ref}/report`}>
                  Report
                </Link>
              )}
              <span className={ui.spacer} />
              <time className={ui.hint} dateTime={t.due_at}>
                due {new Date(t.due_at).toLocaleDateString()}
              </time>
            </li>
          ))}
        </ul>
      ) : (
        <p className={ui.muted}>No follow-up tasks.</p>
      )}
    </section>
  );
}
