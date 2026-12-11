"use client";

import Link from "next/link";
import ui from "@/components/ui/ui.module.css";
import { useSession } from "@/features/session/SessionProvider";
import { useTenantData } from "@/lib/api/useTenantData";
import { ApprovalCard } from "./ApprovalCard";
import { canDecide } from "./format";
import type { Approval } from "./types";

export function ApprovalsInbox() {
  const { activeTenantId, activeMembership } = useSession();
  const pending = useTenantData<Approval[]>(activeTenantId, "/api/v1/approvals?status=pending");
  if (!activeTenantId) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>
          Create a workspace on the <Link href="/dashboard">dashboard</Link> first.
        </p>
      </main>
    );
  }
  const decide = canDecide(activeMembership?.role);
  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <h1 className={ui.h1}>Approvals</h1>
      <p className={ui.muted}>
        Agent actions waiting for a person. You see the exact action; editing it creates a new
        version that needs its own approval. Approvals expire after 24 hours.
        {!decide && " Your role can view approvals but not decide them."}
      </p>
      {pending.result === null ? (
        <p className={ui.muted}>Loading…</p>
      ) : !pending.result.ok ? (
        <p className={ui.alert} role="alert">
          {pending.result.error.message}
        </p>
      ) : pending.result.data.length === 0 ? (
        <p className={ui.muted}>Nothing is waiting for approval.</p>
      ) : (
        pending.result.data.map((a) => (
          <ApprovalCard
            key={a.id}
            tenantId={activeTenantId}
            approval={a}
            canDecide={decide}
            onDone={pending.reload}
          />
        ))
      )}
    </main>
  );
}
