"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import ui from "@/components/ui/ui.module.css";
import { AgentForm } from "@/features/agents/AgentForm";
import { useSession } from "@/features/session/SessionProvider";

export default function NewAgentPage() {
  const router = useRouter();
  const { activeTenantId } = useSession();
  return (
    <main className={ui.page}>
      <h1 className={ui.h1}>New agent</h1>
      <p className={ui.muted}>
        New agents start as drafts with no tools. Grant tools after creating it.
      </p>
      {activeTenantId ? (
        <AgentForm tenantId={activeTenantId} onSaved={(a) => router.push(`/agents/${a.id}`)} />
      ) : (
        <p className={ui.muted}>
          Create a workspace on the <Link href="/dashboard">dashboard</Link> first.
        </p>
      )}
    </main>
  );
}
