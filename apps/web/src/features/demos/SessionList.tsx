"use client";

import Link from "next/link";
import { useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { useSession } from "@/features/session/SessionProvider";
import { useTenantData } from "@/lib/api/useTenantData";
import { sessionStatusText, utcText } from "./format";
import type { DemoSession } from "./types";

export function SessionList() {
  const { activeTenantId } = useSession();
  const [status, setStatus] = useState("");
  const list = useTenantData<DemoSession[]>(
    activeTenantId,
    status ? `/api/v1/demo-sessions?status=${status}` : "/api/v1/demo-sessions",
  );
  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div className={ui.row}>
        <h1 className={ui.h1}>Demo sessions</h1>
        <span className={ui.spacer} />
        <Link className={ui.link} href="/demos">
          Demo Studio
        </Link>
        <select
          className={ui.input}
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          aria-label="Filter sessions"
        >
          <option value="">All sessions</option>
          <option value="scheduled">Scheduled</option>
          <option value="waiting">Lobby open</option>
          <option value="cancelled">Cancelled</option>
          <option value="no_show">No-show</option>
          <option value="failed">Failed</option>
        </select>
      </div>
      {list.result === null ? (
        <p className={ui.muted}>Loading…</p>
      ) : !list.result.ok ? (
        <p className={ui.alert} role="alert">
          {list.result.error.message}
        </p>
      ) : list.result.data.length === 0 ? (
        <p className={ui.muted}>No sessions.</p>
      ) : (
        <div className={ui.tableWrap}>
          <table className={ui.table}>
            <thead>
              <tr>
                <th>When (session timezone)</th>
                <th>UTC</th>
                <th>Demo</th>
                <th>Type</th>
                <th>Guest</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {list.result.data.map((s) => (
                <tr key={s.id}>
                  <td>
                    <Link className={ui.link} href={`/demo-sessions/${s.id}`}>
                      {s.start_local}
                    </Link>
                  </td>
                  <td>{utcText(s.start_at)}</td>
                  <td>
                    {s.demo_name} (v{s.demo_version})
                  </td>
                  <td>{s.mode === "booking" ? "Booked" : "Group"}</td>
                  <td>{s.booking ? s.booking.attendee_name : `up to ${s.capacity}`}</td>
                  <td>{sessionStatusText(s.status)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </main>
  );
}
