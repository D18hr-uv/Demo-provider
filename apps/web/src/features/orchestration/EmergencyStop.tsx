"use client";

import { useEffect, useState, type FormEvent } from "react";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { canStop } from "./format";
import type { StopState } from "./types";

const EVENT = "aisw:emergency-stop";
const PATH = "/api/v1/governance/emergency-stop";

function useStopState(tenantId: string | null) {
  const state = useTenantData<StopState>(tenantId, tenantId ? PATH : null);
  const { reload } = state;
  useEffect(() => {
    window.addEventListener(EVENT, reload);
    const timer = setInterval(reload, 15000);
    return () => {
      window.removeEventListener(EVENT, reload);
      clearInterval(timer);
    };
  }, [reload]);
  return state;
}

async function setStop(tenantId: string, active: boolean, reason: string): Promise<string | null> {
  const r = await apiRequest<StopState>("POST", PATH, { tenantId, body: { active, reason } });
  window.dispatchEvent(new Event(EVENT));
  return r.ok ? null : r.error.message;
}

/** Shown on every workspace page while the stop is on. */
export function EmergencyStopBanner({
  tenantId,
  role,
}: {
  tenantId: string | null;
  role: string | undefined;
}) {
  const state = useStopState(tenantId);
  const [error, setError] = useState<string | null>(null);
  if (!tenantId || !state.result?.ok || !state.result.data.active) return null;
  const s = state.result.data;
  return (
    <div className={ui.alert} role="alert" data-testid="emergency-banner">
      <strong>Emergency stop is on — agents cannot take actions.</strong> Reading data still works.
      {s.reason && <> Reason: {s.reason}</>}
      {canStop(role) && (
        <>
          {" "}
          <button
            type="button"
            className={`${ui.button} ${ui.secondary}`}
            onClick={async () => setError(await setStop(tenantId, false, "Lifted from the banner"))}
          >
            Turn off emergency stop
          </button>
        </>
      )}
      {error && <span> {error}</span>}
    </div>
  );
}

/** Owner/admin control on the agents page. */
export function EmergencyStopControl({
  tenantId,
  role,
}: {
  tenantId: string;
  role: string | undefined;
}) {
  const state = useStopState(tenantId);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!canStop(role) || !state.result?.ok || state.result.data.active) return null;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const reason = String(new FormData(event.currentTarget).get("reason") ?? "");
    const failure = await setStop(tenantId, true, reason);
    setError(failure);
    if (!failure) setOpen(false);
  }

  return open ? (
    <form className={ui.row} onSubmit={submit} aria-label="Emergency stop">
      <label className={ui.label} htmlFor="stop-reason">
        Reason
      </label>
      <input id="stop-reason" name="reason" className={ui.input} required minLength={5} />
      <button type="submit" className={ui.button}>
        Stop all agents
      </button>
      <button
        type="button"
        className={`${ui.button} ${ui.secondary}`}
        onClick={() => setOpen(false)}
      >
        Back
      </button>
      {error && (
        <span className={ui.alert} role="alert">
          {error}
        </span>
      )}
    </form>
  ) : (
    <button type="button" className={`${ui.button} ${ui.secondary}`} onClick={() => setOpen(true)}>
      Emergency stop
    </button>
  );
}
