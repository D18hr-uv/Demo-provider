"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { canManageDemos, canScheduleDemos, sessionStatusText, utcText, zonedToIso } from "./format";
import type { Availability, BookingLinkInfo, Demo, DemoSession } from "./types";

function absolute(path: string): string {
  return typeof window === "undefined" ? path : `${window.location.origin}${path}`;
}

export function LinksPanel({
  demo,
  tenantId,
  role,
}: {
  demo: Demo;
  tenantId: string | null;
  role: string | undefined;
}) {
  const link = useTenantData<BookingLinkInfo | null>(
    tenantId,
    `/api/v1/demos/${demo.id}/booking-link`,
  );
  const sessions = useTenantData<DemoSession[]>(
    tenantId,
    `/api/v1/demo-sessions?demo_id=${demo.id}`,
  );
  const avail = useTenantData<Availability>(tenantId, "/api/v1/scheduling/availability");
  const [msg, setMsg] = useState<string | null>(null);
  const [shown, setShown] = useState<string | null>(null);
  const [local, setLocal] = useState("");
  const [tz, setTz] = useState<string | null>(null);
  const zone = tz ?? (avail.result?.ok ? avail.result.data.timezone : "UTC");

  async function newLink() {
    const r = await apiRequest<BookingLinkInfo>("POST", `/api/v1/demos/${demo.id}/booking-link`, {
      tenantId,
    });
    setMsg(r.ok ? "New booking link created. The old one no longer works." : r.error.message);
    link.reload();
  }
  async function revokeLink() {
    const r = await apiRequest("DELETE", `/api/v1/demos/${demo.id}/booking-link`, { tenantId });
    setMsg(r.ok ? "Booking link turned off." : r.error.message);
    link.reload();
  }

  async function scheduleSession(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (!local) {
      setMsg("Choose a start time.");
      return;
    }
    const capacity = Number(form.get("capacity"));
    const r = await apiRequest<{ join_url: string; session: DemoSession }>(
      "POST",
      `/api/v1/demos/${demo.id}/sessions`,
      {
        tenantId,
        body: { start_at: zonedToIso(local, zone), timezone: zone, capacity },
      },
    );
    if (!r.ok) {
      setMsg(r.error.message);
      return;
    }
    setMsg(null);
    setShown(absolute(r.data.join_url));
    sessions.reload();
  }

  const current = link.result?.ok ? link.result.data : null;
  return (
    <section className={ui.card} aria-labelledby="links-h">
      <h2 id="links-h" className={ui.h2}>
        Share
      </h2>

      <h3>Booking link</h3>
      <p className={ui.hint}>
        A public page where people pick a free time. Each booking becomes its own session with a
        personal link, emailed to them (local Mailpit inbox).
      </p>
      {current ? (
        <div className={ui.row}>
          <a
            className={ui.link}
            href={current.url}
            target="_blank"
            rel="noreferrer"
            data-testid="booking-link"
          >
            {absolute(current.url)}
          </a>
          <span className={`${ui.badge} ${ui.badgeAllow}`}>Active</span>
        </div>
      ) : (
        <p className={ui.muted}>No booking link.</p>
      )}
      {canManageDemos(role) && (
        <div className={ui.row}>
          <button type="button" className={ui.button} onClick={newLink}>
            {current ? "Replace booking link" : "Create booking link"}
          </button>
          {current && (
            <button type="button" className={`${ui.button} ${ui.secondary}`} onClick={revokeLink}>
              Turn off booking link
            </button>
          )}
        </div>
      )}

      <h3>Group session</h3>
      <p className={ui.hint}>
        One session at a set time with one shared link. Seats, expiry and the number of joins are
        limited; you can revoke the link at any time.
      </p>
      {canScheduleDemos(role) && (
        <form className={ui.form} onSubmit={scheduleSession} aria-label="Schedule a group session">
          <label className={ui.field}>
            <span className={ui.label}>Starts at ({zone})</span>
            <input
              className={ui.input}
              type="datetime-local"
              value={local}
              onChange={(e) => setLocal(e.target.value)}
              aria-describedby="utc-equivalent"
            />
            <span className={ui.hint} id="utc-equivalent" data-testid="utc-equivalent">
              {local ? `= ${utcText(zonedToIso(local, zone))}` : "Times are stored in UTC."}
            </span>
          </label>
          <label className={ui.field}>
            <span className={ui.label}>Timezone</span>
            <input
              className={ui.input}
              value={zone}
              onChange={(e) => setTz(e.target.value)}
              aria-label="Timezone"
            />
          </label>
          <label className={ui.field}>
            <span className={ui.label}>Seats</span>
            <input
              className={ui.input}
              name="capacity"
              type="number"
              min={1}
              max={50}
              defaultValue={demo.access.capacity}
            />
          </label>
          <button type="submit" className={ui.button}>
            Schedule session
          </button>
        </form>
      )}
      {shown && (
        <div className={ui.card} role="status">
          <p>
            <strong>Session link (shown once):</strong>{" "}
            <a className={ui.link} href={shown} data-testid="shared-link">
              {shown}
            </a>
          </p>
          <p className={ui.hint}>Copy it now. For security only a fingerprint of it is stored.</p>
        </div>
      )}
      {msg && <p role="status">{msg}</p>}

      <h3>Sessions</h3>
      {sessions.result?.ok && sessions.result.data.length > 0 ? (
        <ul className={ui.list}>
          {sessions.result.data.map((s) => (
            <li key={s.id} className={ui.row}>
              <Link className={ui.link} href={`/demo-sessions/${s.id}`}>
                {s.start_local}
              </Link>
              <span className={ui.hint} title={utcText(s.start_at)}>
                {utcText(s.start_at)}
              </span>
              <span className={ui.badge}>{s.mode === "booking" ? "Booked" : "Group"}</span>
              <span className={ui.badge}>{sessionStatusText(s.status)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className={ui.muted}>No sessions yet.</p>
      )}
    </section>
  );
}
