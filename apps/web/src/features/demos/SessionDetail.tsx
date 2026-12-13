"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { type FormEvent, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { useSession } from "@/features/session/SessionProvider";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import {
  canScheduleDemos,
  endReasonText,
  inviteStateText,
  sessionStatusText,
  utcText,
} from "./format";
import type { DemoSession, Invite, SessionEvent } from "./types";

const ENDED = new Set(["completed", "cancelled", "no_show", "failed"]);

export function SessionDetail() {
  const { id } = useParams<{ id: string }>();
  const { activeTenantId, activeMembership } = useSession();
  const session = useTenantData<DemoSession>(activeTenantId, `/api/v1/demo-sessions/${id}`);
  const events = useTenantData<SessionEvent[]>(
    activeTenantId,
    `/api/v1/demo-sessions/${id}/events`,
  );
  const [msg, setMsg] = useState<string | null>(null);
  const [shown, setShown] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const can = canScheduleDemos(activeMembership?.role);

  function reload() {
    session.reload();
    events.reload();
  }

  async function cancel() {
    const r = await apiRequest("POST", `/api/v1/demo-sessions/${id}/cancel`, {
      tenantId: activeTenantId,
      body: {},
    });
    setConfirming(false);
    setMsg(r.ok ? "Session cancelled. All its links stopped working." : r.error.message);
    reload();
  }

  async function revoke(inv: Invite) {
    const r = await apiRequest("POST", `/api/v1/demo-invites/${inv.id}/revoke`, {
      tenantId: activeTenantId,
    });
    setMsg(r.ok ? "Link revoked." : r.error.message);
    reload();
  }

  async function addInvite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const r = await apiRequest<{ join_url: string }>(
      "POST",
      `/api/v1/demo-sessions/${id}/invites`,
      {
        tenantId: activeTenantId,
        body: {
          role: form.get("role"),
          label: String(form.get("label") ?? ""),
          max_uses: Number(form.get("max_uses")),
        },
      },
    );
    if (!r.ok) {
      setMsg(r.error.message);
      return;
    }
    setShown(`${window.location.origin}${r.data.join_url}`);
    reload();
  }

  if (session.result === null)
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  if (!session.result.ok)
    return (
      <main className={ui.page}>
        <p className={ui.alert} role="alert">
          {session.result.error.message}
        </p>
      </main>
    );
  const s = session.result.data;
  const ended = ENDED.has(s.status);

  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <Link className={ui.link} href="/demo-sessions">
        All sessions
      </Link>
      <h1 className={ui.h1}>
        {s.demo_name} <span className={ui.badge}>v{s.demo_version}</span>
      </h1>
      <div className={ui.card}>
        <p>
          <strong>{s.start_local}</strong> <span className={ui.hint}>= {utcText(s.start_at)}</span>
        </p>
        <p className={ui.row}>
          <span className={ui.badge} data-testid="session-status">
            {sessionStatusText(s.status)}
          </span>
          <span className={ui.badge}>
            {s.mode === "booking" ? "Booked by a guest" : "Group session"}
          </span>
          <span className={`${ui.badge} ${ui.badgeWarn}`}>Room: {s.provider_mode}</span>
        </p>
        {s.room_note && <p className={ui.hint}>{s.room_note}</p>}
        {ended && (
          <Link className={ui.button} href={`/demo-sessions/${s.id}/report`}>
            Open report
          </Link>
        )}
        {["waiting", "live", "degraded"].includes(s.status) && (
          <div className={ui.row}>
            <Link className={ui.button} href={`/demo-sessions/${s.id}/room?role=observer`}>
              Watch as observer
            </Link>
            {can && (
              <Link className={ui.button} href={`/demo-sessions/${s.id}/room?role=cohost`}>
                Join as co-host
              </Link>
            )}
            <span className={ui.hint}>
              {s.controller === "human" ? "A person is presenting." : "The AI host is presenting."}
              {s.host_state === "fallback"
                ? " The AI host could not join; guests see the presentation."
                : ""}
            </span>
          </div>
        )}
        {endReasonText(s.end_reason) && <p className={ui.hint}>{endReasonText(s.end_reason)}</p>}
        {s.booking && (
          <p>
            Guest: {s.booking.attendee_name} · {s.booking.attendee_email} · their timezone{" "}
            {s.booking.attendee_timezone}
          </p>
        )}
        <p className={ui.hint}>
          Seats {s.capacity} · lobby opens {s.lobby_minutes} min before · late entry{" "}
          {s.late_join_minutes} min
        </p>
        {can && !ended && (
          <div className={ui.row}>
            {confirming ? (
              <>
                <span>
                  Cancel this session? Every link to it stops working
                  {s.booking ? " and the guest is emailed" : ""}.
                </span>
                <button type="button" className={ui.button} onClick={cancel}>
                  Yes, cancel session
                </button>
                <button
                  type="button"
                  className={`${ui.button} ${ui.secondary}`}
                  onClick={() => setConfirming(false)}
                >
                  Keep it
                </button>
              </>
            ) : (
              <button
                type="button"
                className={`${ui.button} ${ui.secondary}`}
                onClick={() => setConfirming(true)}
              >
                Cancel session
              </button>
            )}
          </div>
        )}
      </div>

      <section className={ui.card} aria-labelledby="links-h">
        <h2 id="links-h" className={ui.h2}>
          Links
        </h2>
        <div className={ui.tableWrap}>
          <table className={ui.table}>
            <thead>
              <tr>
                <th>For</th>
                <th>Role</th>
                <th>Expires (UTC)</th>
                <th>Joins used</th>
                <th>State</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(s.invites ?? []).map((inv) => (
                <tr key={inv.id}>
                  <td>{inv.label || "—"}</td>
                  <td>{inv.role}</td>
                  <td>{utcText(inv.expires_at)}</td>
                  <td>
                    {inv.use_count} of {inv.max_uses}
                  </td>
                  <td data-testid="invite-state">{inviteStateText(inv.state)}</td>
                  <td>
                    {can && inv.state === "active" && (
                      <button
                        type="button"
                        className={`${ui.button} ${ui.secondary}`}
                        onClick={() => revoke(inv)}
                      >
                        Revoke
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {can && !ended && (
          <form className={ui.row} onSubmit={addInvite} aria-label="Add a link">
            <select className={ui.input} name="role" aria-label="Role" defaultValue="observer">
              <option value="attendee">Guest</option>
              <option value="observer">Observer (watch only)</option>
              <option value="cohost">Co-host (can take over from the AI)</option>
            </select>
            <input
              className={ui.input}
              name="label"
              placeholder="Who is it for?"
              maxLength={100}
              aria-label="Label"
            />
            <input
              className={ui.input}
              name="max_uses"
              type="number"
              min={1}
              max={500}
              defaultValue={1}
              aria-label="Joins allowed"
            />
            <button type="submit" className={ui.button}>
              Create link
            </button>
          </form>
        )}
        {shown && (
          <p role="status">
            <strong>New link (shown once):</strong>{" "}
            <a className={ui.link} href={shown}>
              {shown}
            </a>
          </p>
        )}
      </section>

      <section className={ui.card} aria-labelledby="people-h">
        <h2 id="people-h" className={ui.h2}>
          People
        </h2>
        {(s.participants ?? []).length === 0 ? (
          <p className={ui.muted}>Nobody has joined.</p>
        ) : (
          <ul className={ui.list}>
            {(s.participants ?? []).map((p) => (
              <li key={p.id}>
                {p.display_name} ({p.role}) · joined {utcText(p.joined_at)}
                {p.left_at ? ` · left ${utcText(p.left_at)}` : " · in lobby"}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className={ui.card} aria-labelledby="events-h">
        <h2 id="events-h" className={ui.h2}>
          History
        </h2>
        <ol className={ui.steps}>
          {(events.result?.ok ? events.result.data : []).map((e, i) => (
            <li key={i}>
              {utcText(e.occurred_at)} — {e.event_type} ({e.actor})
            </li>
          ))}
        </ol>
      </section>
      {msg && <p role="status">{msg}</p>}
    </main>
  );
}
