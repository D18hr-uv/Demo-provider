"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import ui from "@/components/ui/ui.module.css";
import { EmergencyStopBanner } from "@/features/orchestration/EmergencyStop";
import { useSession } from "./SessionProvider";

export function WorkspaceShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const session = useSession();
  const { state, activeTenantId, activeMembership, setActiveTenant, signOut } = session;

  useEffect(() => {
    if (state.status === "signed_out") router.replace("/login");
  }, [state.status, router]);

  // Always render {children}: pages own their signed-out/loading states (Next.js instant
  // navigation validation needs every segment in the render tree).
  return (
    <>
      {state.status === "signed_in" ? (
        <header className={ui.header}>
          <div className={`${ui.headerInner} ${ui.row}`}>
            <nav className={`${ui.row} ${ui.nav}`} aria-label="Main">
              <Link href="/dashboard">AI Sales Workforce</Link>
              <Link href="/business">Business</Link>
              <Link href="/knowledge">Knowledge</Link>
              <Link href="/leads">Leads</Link>
              <Link href="/pipeline">Pipeline</Link>
              <Link href="/agents">Agents</Link>
              <Link href="/conversations">Conversations</Link>
              <Link href="/demos">Demo Studio</Link>
              <Link href="/approvals">Approvals</Link>
              <Link href="/analytics">Analytics</Link>
              <Link href="/usage">Usage</Link>
              <Link href="/status">Status</Link>
            </nav>
            <span className={ui.badge}>Prototype auth</span>
            <span className={ui.spacer} />
            {state.memberships.length > 0 && (
              <label className={ui.row}>
                <span className={ui.hint}>Tenant</span>
                <select
                  className={ui.input}
                  value={activeTenantId ?? ""}
                  onChange={(e) => setActiveTenant(e.target.value)}
                  aria-label="Active tenant"
                >
                  {state.memberships.map((m) => (
                    <option key={m.tenant_id} value={m.tenant_id}>
                      {m.tenant_name} ({m.role})
                    </option>
                  ))}
                </select>
              </label>
            )}
            <span className={ui.hint}>{state.user.email}</span>
            <button
              type="button"
              className={`${ui.button} ${ui.secondary}`}
              onClick={async () => {
                await signOut();
                router.replace("/login");
              }}
            >
              Sign out
            </button>
          </div>
        </header>
      ) : (
        <p className={ui.page} role="status">
          {state.status === "error" ? `Could not load your session: ${state.message}` : "Loading…"}
        </p>
      )}
      {state.status === "signed_in" && (
        <div className={ui.page}>
          <EmergencyStopBanner tenantId={activeTenantId} role={activeMembership?.role} />
        </div>
      )}
      {children}
    </>
  );
}
