"use client";

import { useRouter } from "next/navigation";
import ui from "@/components/ui/ui.module.css";
import { BusinessForm } from "@/features/businesses/BusinessForm";
import { canManage, useSession } from "@/features/session/SessionProvider";

export default function NewBusinessPage() {
  const router = useRouter();
  const { activeTenantId, activeMembership } = useSession();
  if (!activeTenantId) return <main className={ui.page} />;
  return (
    <main className={ui.page}>
      <h1 className={ui.h1}>New business profile</h1>
      <p className={ui.muted}>
        Business identity for {activeMembership?.tenant_name}. Fields marked * are required.
      </p>
      {canManage(activeMembership?.role) ? (
        <BusinessForm tenantId={activeTenantId} onSaved={(b) => router.push(`/business/${b.id}`)} />
      ) : (
        <p className={ui.alert}>Only owners and admins can create business profiles.</p>
      )}
    </main>
  );
}
