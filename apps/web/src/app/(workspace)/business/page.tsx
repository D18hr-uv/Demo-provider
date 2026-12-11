"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import type { Business } from "@/features/businesses/types";
import { canManage, useSession } from "@/features/session/SessionProvider";
import { apiRequest, type ApiResult } from "@/lib/api/client";

export default function BusinessListPage() {
  const { activeTenantId, activeMembership } = useSession();
  const [result, setResult] = useState<{ tenantId: string; r: ApiResult<Business[]> } | null>(null);

  useEffect(() => {
    if (!activeTenantId) return;
    let cancelled = false;
    apiRequest<Business[]>("GET", "/api/v1/businesses", { tenantId: activeTenantId }).then((r) => {
      if (!cancelled) setResult({ tenantId: activeTenantId, r });
    });
    return () => {
      cancelled = true;
    };
  }, [activeTenantId]);

  if (!activeTenantId) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>
          Create a workspace on the <Link href="/dashboard">dashboard</Link> first.
        </p>
      </main>
    );
  }
  const current = result?.tenantId === activeTenantId ? result.r : null;

  return (
    <main className={ui.page}>
      <div className={ui.row}>
        <div>
          <h1 className={ui.h1}>Business profiles</h1>
          <p className={ui.muted}>{activeMembership?.tenant_name}</p>
        </div>
        <span className={ui.spacer} />
        {canManage(activeMembership?.role) && (
          <Link className={ui.button} href="/business/new">
            New business
          </Link>
        )}
      </div>
      <section className={ui.card} aria-busy={current === null}>
        {current === null ? (
          <p className={ui.muted}>Loading…</p>
        ) : !current.ok ? (
          <p className={ui.alert} role="alert">
            {current.error.message}
          </p>
        ) : current.data.length === 0 ? (
          <p className={ui.muted}>No business profile yet.</p>
        ) : (
          <ul className={ui.list}>
            {current.data.map((b) => (
              <li key={b.id} className={ui.row}>
                <Link className={ui.link} href={`/business/${b.id}`}>
                  {b.display_name}
                </Link>
                <span className={ui.hint}>
                  {b.industry} · {b.country} · {b.timezone}
                </span>
                <span className={ui.spacer} />
                <span className={ui.badge}>{b.status}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
