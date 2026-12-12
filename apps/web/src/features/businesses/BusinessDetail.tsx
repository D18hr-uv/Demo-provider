"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { BusinessForm } from "@/features/businesses/BusinessForm";
import { CatalogPanel } from "@/features/catalog/CatalogPanel";
import { WidgetSettings } from "@/features/webchat/WidgetSettings";
import type { Business } from "@/features/businesses/types";
import { canManage, useSession } from "@/features/session/SessionProvider";
import { apiRequest, type ApiResult } from "@/lib/api/client";

export function BusinessDetail() {
  const { id } = useParams<{ id: string }>();
  const { activeTenantId, activeMembership } = useSession();
  const [result, setResult] = useState<ApiResult<Business> | null>(null);
  const [savedAt, setSavedAt] = useState<string | null>(null);

  useEffect(() => {
    if (!activeTenantId) return;
    let cancelled = false;
    apiRequest<Business>("GET", `/api/v1/businesses/${id}`, { tenantId: activeTenantId }).then(
      (r) => {
        if (!cancelled) setResult(r);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [activeTenantId, id]);

  if (!activeTenantId || result === null) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  }
  if (!result.ok) {
    return (
      <main className={ui.page}>
        <p className={ui.alert} role="alert">
          {result.status === 404
            ? "This business was not found in the current workspace."
            : result.error.message}
        </p>
        <Link href="/business">Back to businesses</Link>
      </main>
    );
  }
  const b = result.data;
  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div className={ui.row}>
        <h1 className={ui.h1}>{b.display_name}</h1>
        <span className={ui.badge}>{b.status}</span>
        <span className={ui.hint}>version {b.version}</span>
        <span className={ui.spacer} />
        <Link className={ui.link} href={`/business/${b.id}/icp`}>
          Ideal customer profile
        </Link>
      </div>
      <p className={ui.muted} role="status">
        {savedAt ? `Saved at ${savedAt}.` : "Edit the business identity below."}
      </p>
      <BusinessForm
        key={b.version}
        tenantId={activeTenantId}
        business={b}
        readOnly={!canManage(activeMembership?.role)}
        onSaved={(updated) => {
          setResult({ ok: true, data: updated, requestId: "", meta: {} });
          setSavedAt(new Date().toLocaleTimeString());
        }}
      />
      <CatalogPanel
        tenantId={activeTenantId}
        businessId={b.id}
        canEdit={canManage(activeMembership?.role)}
      />
      <WidgetSettings tenantId={activeTenantId} businessId={b.id} role={activeMembership?.role} />
    </main>
  );
}
