"use client";

import { type FormEvent, useEffect, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { canManageAvailability } from "@/features/demos/format";
import type { Availability } from "@/features/demos/types";
import { useSession } from "@/features/session/SessionProvider";
import { apiRequest } from "@/lib/api/client";

const DAYS: readonly (readonly [string, string])[] = [
  ["mon", "Monday"],
  ["tue", "Tuesday"],
  ["wed", "Wednesday"],
  ["thu", "Thursday"],
  ["fri", "Friday"],
  ["sat", "Saturday"],
  ["sun", "Sunday"],
];

export function AvailabilityForm() {
  const { activeTenantId, activeMembership } = useSession();
  const [a, setA] = useState<Availability | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const editable = canManageAvailability(activeMembership?.role);

  useEffect(() => {
    if (!activeTenantId) return;
    apiRequest<Availability>("GET", "/api/v1/scheduling/availability", {
      tenantId: activeTenantId,
    }).then((r) => r.ok && setA(r.data));
  }, [activeTenantId]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!a) return;
    const form = new FormData(event.currentTarget);
    const weekly: Record<string, string[][]> = {};
    for (const [d] of DAYS) {
      if (form.get(`${d}-on`))
        weekly[d] = [[String(form.get(`${d}-from`)), String(form.get(`${d}-to`))]];
    }
    const holidays = String(form.get("holidays") ?? "")
      .split(",")
      .map((x) => x.trim())
      .filter(Boolean);
    const r = await apiRequest<Availability>("PUT", "/api/v1/scheduling/availability", {
      tenantId: activeTenantId,
      body: {
        timezone: String(form.get("timezone")).trim(),
        weekly,
        holidays,
        buffer_minutes: Number(form.get("buffer_minutes")),
        min_notice_minutes: Number(form.get("min_notice_hours")) * 60,
        booking_window_days: Number(form.get("booking_window_days")),
        max_concurrent: Number(form.get("max_concurrent")),
      },
    });
    if (!r.ok) {
      setMsg(r.error.message);
      return;
    }
    setA(r.data);
    setMsg("Saved.");
  }

  if (!a)
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <h1 className={ui.h1}>Demo availability</h1>
      <p className={ui.hint}>
        When people can book demos through a booking link. Times are in the timezone below and
        stored in UTC; daylight-saving changes are handled for you.
        {!a.saved && " These are the defaults until you save."}
      </p>
      <form className={`${ui.card} ${ui.form}`} onSubmit={submit} aria-label="Availability">
        <fieldset disabled={!editable} className={ui.stack}>
          <label className={ui.field}>
            <span className={ui.label}>Timezone</span>
            <input className={ui.input} name="timezone" defaultValue={a.timezone} />
          </label>
          {DAYS.map(([d, label]) => {
            const range = a.weekly[d]?.[0];
            return (
              <div key={d} className={ui.row}>
                <label className={ui.row}>
                  <input type="checkbox" name={`${d}-on`} defaultChecked={Boolean(range)} />
                  {label}
                </label>
                <input
                  className={ui.input}
                  type="time"
                  name={`${d}-from`}
                  defaultValue={range?.[0] ?? "09:00"}
                  aria-label={`${label} from`}
                />
                <input
                  className={ui.input}
                  type="time"
                  name={`${d}-to`}
                  defaultValue={range?.[1] ?? "17:00"}
                  aria-label={`${label} to`}
                />
              </div>
            );
          })}
          <label className={ui.field}>
            <span className={ui.label}>Holidays (YYYY-MM-DD, comma-separated)</span>
            <input className={ui.input} name="holidays" defaultValue={a.holidays.join(", ")} />
          </label>
          <label className={ui.field}>
            <span className={ui.label}>Gap between demos (minutes)</span>
            <input
              className={ui.input}
              type="number"
              name="buffer_minutes"
              min={0}
              max={120}
              defaultValue={a.buffer_minutes}
            />
          </label>
          <label className={ui.field}>
            <span className={ui.label}>Minimum notice (hours)</span>
            <input
              className={ui.input}
              type="number"
              name="min_notice_hours"
              min={0}
              max={168}
              defaultValue={a.min_notice_minutes / 60}
            />
          </label>
          <label className={ui.field}>
            <span className={ui.label}>How far ahead people can book (days)</span>
            <input
              className={ui.input}
              type="number"
              name="booking_window_days"
              min={1}
              max={90}
              defaultValue={a.booking_window_days}
            />
          </label>
          <label className={ui.field}>
            <span className={ui.label}>Demos at the same time</span>
            <input
              className={ui.input}
              type="number"
              name="max_concurrent"
              min={1}
              max={20}
              defaultValue={a.max_concurrent}
            />
          </label>
          {editable && (
            <button type="submit" className={ui.button}>
              Save availability
            </button>
          )}
        </fieldset>
      </form>
      {!editable && <p className={ui.hint}>Owners and admins can change availability.</p>}
      {msg && <p role="status">{msg}</p>}
    </main>
  );
}
