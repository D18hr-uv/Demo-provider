"use client";

import Link from "next/link";
import ui from "@/components/ui/ui.module.css";
import { useSession } from "@/features/session/SessionProvider";
import { CreateTenantForm } from "@/features/tenants/CreateTenantForm";

export default function DashboardPage() {
  const { state, activeMembership } = useSession();
  if (state.status !== "signed_in") return <main className={ui.page} />;
  return (
    <main className={ui.page}>
      <h1 className={ui.h1}>Welcome, {state.user.display_name}</h1>
      <p className={ui.muted}>
        {activeMembership
          ? `Active workspace: ${activeMembership.tenant_name} (${activeMembership.role}).`
          : "You have no workspace yet. Create one to set up a business."}
      </p>
      {activeMembership && (
        <section className={ui.card}>
          <p>
            Next step: <Link href="/business">set up your business profile</Link>.
          </p>
        </section>
      )}
      <CreateTenantForm />
    </main>
  );
}
