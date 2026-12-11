"use client";

import Link from "next/link";
import ui from "@/components/ui/ui.module.css";
import { AskPanel } from "@/features/knowledge/AskPanel";
import { STATUS_LABEL, type Source } from "@/features/knowledge/types";
import { UploadForm } from "@/features/knowledge/UploadForm";
import { canManage, useSession } from "@/features/session/SessionProvider";
import { usePolling } from "@/lib/api/usePolling";
import { useTenantData } from "@/lib/api/useTenantData";

export default function KnowledgePage() {
  const { activeTenantId, activeMembership } = useSession();
  const { result, reload } = useTenantData<Source[]>(activeTenantId, "/api/v1/knowledge/sources");
  const processing = !!result?.ok && result.data.some((s) => s.status === "processing");
  usePolling(processing, reload);

  if (!activeTenantId) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  }
  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div>
        <h1 className={ui.h1}>Knowledge</h1>
        <p className={ui.muted}>{activeMembership?.tenant_name}</p>
      </div>
      <section className={ui.card} aria-labelledby="sources-h" aria-busy={result === null}>
        <h2 id="sources-h" className={ui.h2}>
          Sources
        </h2>
        {result === null ? (
          <p className={ui.muted}>Loading…</p>
        ) : !result.ok ? (
          <p className={ui.alert} role="alert">
            {result.error.message}
          </p>
        ) : result.data.length === 0 ? (
          <p className={ui.muted}>No documents yet.</p>
        ) : (
          <ul className={ui.list}>
            {result.data.map((s) => (
              <li key={s.id} className={ui.row}>
                <Link className={ui.link} href={`/knowledge/${s.id}`}>
                  {s.title}
                </Link>
                <span className={ui.hint}>
                  {s.file_type.toUpperCase()} · v{s.version} · {s.chunk_count} parts
                </span>
                <span className={ui.spacer} />
                <span
                  className={`${ui.badge} ${
                    s.status === "active"
                      ? ui.badgeAllow
                      : s.status === "failed" || s.status === "deleted"
                        ? ui.badgeDeny
                        : ""
                  }`}
                  data-testid={`status-${s.title}`}
                >
                  {STATUS_LABEL[s.status]}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <AskPanel tenantId={activeTenantId} />
      {canManage(activeMembership?.role) && (
        <UploadForm tenantId={activeTenantId} onUploaded={reload} />
      )}
    </main>
  );
}
