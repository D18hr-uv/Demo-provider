"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { apiRequest, type ApiResult } from "@/lib/api/client";

export type Membership = { tenant_id: string; tenant_name: string; role: string };
export type User = { id: string; email: string; display_name: string };
type Me = { user: User; memberships: Membership[] };

type SessionState =
  | { status: "loading" }
  | { status: "signed_out" }
  | { status: "error"; message: string }
  | { status: "signed_in"; user: User; memberships: Membership[] };

type SessionValue = {
  state: SessionState;
  activeTenantId: string | null;
  activeMembership: Membership | null;
  setActiveTenant: (tenantId: string) => void;
  refresh: () => Promise<void>;
  signOut: () => Promise<void>;
};

const STORAGE_KEY = "aisw.activeTenant";
const SessionContext = createContext<SessionValue | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<SessionState>({ status: "loading" });
  const [activeTenantId, setActiveTenantId] = useState<string | null>(null);

  const apply = useCallback((r: ApiResult<Me>) => {
    if (r.ok) {
      setState({ status: "signed_in", ...r.data });
      const stored = window.localStorage.getItem(STORAGE_KEY);
      const ids = r.data.memberships.map((m) => m.tenant_id);
      setActiveTenantId(stored && ids.includes(stored) ? stored : (ids[0] ?? null));
    } else if (r.status === 401) {
      setState({ status: "signed_out" });
    } else {
      setState({ status: "error", message: r.error.message });
    }
  }, []);

  const refresh = useCallback(async () => {
    apply(await apiRequest<Me>("GET", "/api/v1/me"));
  }, [apply]);

  useEffect(() => {
    let cancelled = false;
    apiRequest<Me>("GET", "/api/v1/me").then((r) => {
      if (!cancelled) apply(r);
    });
    return () => {
      cancelled = true;
    };
  }, [apply]);

  const setActiveTenant = useCallback((tenantId: string) => {
    window.localStorage.setItem(STORAGE_KEY, tenantId);
    setActiveTenantId(tenantId);
  }, []);

  const signOut = useCallback(async () => {
    await apiRequest("POST", "/api/v1/auth/logout");
    window.localStorage.removeItem(STORAGE_KEY);
    setActiveTenantId(null);
    setState({ status: "signed_out" });
  }, []);

  const value = useMemo<SessionValue>(() => {
    const memberships = state.status === "signed_in" ? state.memberships : [];
    return {
      state,
      activeTenantId,
      activeMembership: memberships.find((m) => m.tenant_id === activeTenantId) ?? null,
      setActiveTenant,
      refresh,
      signOut,
    };
  }, [state, activeTenantId, setActiveTenant, refresh, signOut]);

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionValue {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside SessionProvider");
  return ctx;
}

export function canManage(role: string | undefined): boolean {
  return role === "owner" || role === "admin";
}
