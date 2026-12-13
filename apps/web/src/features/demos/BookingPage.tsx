"use client";

import { useParams } from "next/navigation";
import { type FormEvent, useEffect, useMemo, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { utcText } from "./format";
import type { BookingPage as Page, BookingResult } from "./types";

function visitorZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

/** Public booking page (no sign-in). Shows only free times and the demo description. */
export function BookingPage() {
  const { key } = useParams<{ key: string }>();
  const zone = useMemo(() => visitorZone(), []);
  const [page, setPage] = useState<Page | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const [done, setDone] = useState<BookingResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [fields, setFields] = useState<Record<string, string>>({});
  const idemKey = useMemo(() => `book-${crypto.randomUUID()}`, []);

  useEffect(() => {
    apiRequest<Page>("GET", `/api/v1/public/book/${key}?tz=${encodeURIComponent(zone)}`).then(
      (r) => (r.ok ? setPage(r.data) : setError(r.error.message)),
    );
  }, [key, zone]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!chosen) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    const r = await apiRequest<BookingResult>("POST", `/api/v1/public/book/${key}`, {
      body: {
        start_at: chosen,
        name: String(form.get("name") ?? "").trim(),
        email: String(form.get("email") ?? "").trim(),
        timezone: zone,
      },
      init: { headers: { "Idempotency-Key": idemKey } },
    });
    setBusy(false);
    if (!r.ok) {
      setError(r.error.message);
      setFields(r.error.fields);
      if (r.error.code === "SLOT_TAKEN") {
        setChosen(null);
        apiRequest<Page>("GET", `/api/v1/public/book/${key}?tz=${encodeURIComponent(zone)}`).then(
          (p) => p.ok && setPage(p.data),
        );
      }
      return;
    }
    setError(null);
    setDone(r.data);
  }

  if (!page)
    return (
      <main className={`${ui.page} ${ui.narrow}`}>
        {error ? (
          <p className={ui.alert} role="alert">
            {error}
          </p>
        ) : (
          <p className={ui.muted}>Loading…</p>
        )}
      </main>
    );

  if (done)
    return (
      <main className={`${ui.page} ${ui.narrow} ${ui.stack}`}>
        <h1 className={ui.h1}>You are booked</h1>
        <p data-testid="booked-time">
          {page.demo.name} on <strong>{done.session.start_local}</strong> (
          {utcText(done.session.start_at)})
        </p>
        <p>
          Your link to join (also sent to your email):{" "}
          <a className={ui.link} href={done.join_url} data-testid="join-link">
            {typeof window !== "undefined"
              ? `${window.location.origin}${done.join_url}`
              : done.join_url}
          </a>
        </p>
        <p className={ui.hint}>Use the same link to change the time or cancel.</p>
      </main>
    );

  const byDay = new Map<string, Page["slots"]>();
  for (const s of page.slots) {
    const day = s.label.split(",")[0];
    byDay.set(day, [...(byDay.get(day) ?? []), s]);
  }

  return (
    <main className={`${ui.page} ${ui.narrow} ${ui.stack}`}>
      <p className={ui.hint}>{page.business_name}</p>
      <h1 className={ui.h1}>{page.demo.name}</h1>
      {page.demo.description && <p>{page.demo.description}</p>}
      <p className={ui.hint}>{page.demo.duration_minutes} minutes · online</p>
      <p className={ui.quote} data-testid="ai-disclosure">
        {page.disclosure}
      </p>
      <p className={ui.hint}>
        {page.recording ? "This session is recorded." : "This session is not recorded."}{" "}
        {page.privacy_notice}
      </p>
      <h2 className={ui.h2}>Choose a time</h2>
      <p className={ui.hint}>Times are shown in your timezone ({page.timezone}).</p>
      {page.slots.length === 0 && <p className={ui.muted}>No free times in the next two weeks.</p>}
      <div className={ui.stack} role="radiogroup" aria-label="Free times">
        {[...byDay.entries()].map(([day, slots]) => (
          <div key={day}>
            <strong>{day}</strong>
            <div className={ui.row}>
              {slots.map((s) => (
                <button
                  key={s.start_at}
                  type="button"
                  role="radio"
                  aria-checked={chosen === s.start_at}
                  className={chosen === s.start_at ? ui.button : `${ui.button} ${ui.secondary}`}
                  title={utcText(s.start_at)}
                  onClick={() => setChosen(s.start_at)}
                >
                  {s.label.split(", ")[1]?.split(" ")[1] ?? s.label}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
      {chosen && (
        <form className={`${ui.card} ${ui.form}`} onSubmit={submit} aria-label="Your details">
          <p>
            Selected: {page.slots.find((s) => s.start_at === chosen)?.label} ({utcText(chosen)})
          </p>
          <label className={ui.field}>
            <span className={ui.label}>Your name</span>
            <input className={ui.input} name="name" required maxLength={100} autoComplete="name" />
            {fields.name && <span className={ui.fieldError}>{fields.name}</span>}
          </label>
          <label className={ui.field}>
            <span className={ui.label}>Email</span>
            <span className={ui.hint}>We send your join link and a reminder here.</span>
            <input className={ui.input} name="email" type="email" required autoComplete="email" />
            {fields.email && <span className={ui.fieldError}>{fields.email}</span>}
          </label>
          <button type="submit" className={ui.button} disabled={busy}>
            {busy ? "Booking…" : "Book this time"}
          </button>
        </form>
      )}
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
    </main>
  );
}
