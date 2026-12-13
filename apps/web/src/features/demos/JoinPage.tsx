"use client";

import { useParams } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { GuestRoom } from "@/features/meeting/GuestRoom";
import { apiRequest } from "@/lib/api/client";
import { utcText } from "./format";
import type { InviteDetails, Lobby } from "./types";

const STORE = "aisw-participant:";

/** Public join page (no sign-in): disclosure and recording policy first, then the lobby. */
export function JoinPage() {
  const { token } = useParams<{ token: string }>();
  const [details, setDetails] = useState<InviteDetails | null>(null);
  const [lobby, setLobby] = useState<Lobby | null>(null);
  const [pt, setPt] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    const saved = window.sessionStorage.getItem(STORE + token);
    apiRequest<InviteDetails>("GET", `/api/v1/public/demo-invites/${token}`).then((r) => {
      if (r.ok) setDetails(r.data);
      else if (!saved) setError(r.error.message);
      if (saved) setPt(saved);
    });
  }, [token]);

  const poll = useCallback(async () => {
    if (!pt) return;
    const r = await apiRequest<Lobby>("GET", "/api/v1/public/demo-lobby", {
      init: { headers: { "X-Participant-Token": pt } },
    });
    if (r.ok) setLobby(r.data);
  }, [pt]);

  useEffect(() => {
    if (!pt) return;
    const first = setTimeout(poll, 0);
    const timer = setInterval(poll, 3000);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [pt, poll]);

  async function join(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email") ?? "").trim();
    const r = await apiRequest<{ participant_token: string; lobby: Lobby }>(
      "POST",
      `/api/v1/public/demo-invites/${token}/join`,
      {
        body: {
          display_name: String(form.get("display_name") ?? "").trim(),
          consent: form.get("consent") === "on",
          ...(email ? { email } : {}),
        },
        init: pt ? { headers: { "X-Participant-Token": pt } } : undefined,
      },
    );
    if (!r.ok) {
      setError(r.error.message);
      return;
    }
    setError(null);
    window.sessionStorage.setItem(STORE + token, r.data.participant_token);
    setPt(r.data.participant_token);
    setLobby(r.data.lobby);
  }

  async function leave() {
    if (!pt) return;
    const r = await apiRequest<Lobby>("POST", `/api/v1/public/demo-invites/${token}/leave`, {
      init: { headers: { "X-Participant-Token": pt } },
    });
    if (r.ok) setLobby(r.data);
  }

  async function cancelBooking() {
    const r = await apiRequest("POST", `/api/v1/public/demo-invites/${token}/cancel`);
    setNotice(
      r.ok ? "Your booking is cancelled. You will get an email confirming it." : r.error.message,
    );
  }

  async function reschedule(startAt: string) {
    const r = await apiRequest<{ session: { start_local: string } }>(
      "POST",
      `/api/v1/public/demo-invites/${token}/reschedule`,
      { body: { start_at: startAt } },
    );
    setNotice(
      r.ok
        ? `Moved to ${r.data.session.start_local}. We emailed you the new time.`
        : r.error.message,
    );
    if (r.ok)
      apiRequest<InviteDetails>("GET", `/api/v1/public/demo-invites/${token}`).then(
        (d) => d.ok && setDetails(d.data),
      );
  }

  if (error && !details && !lobby)
    return (
      <main className={`${ui.page} ${ui.narrow}`}>
        <p className={ui.alert} role="alert" data-testid="join-error">
          {error}
        </p>
      </main>
    );
  if (lobby && !lobby.you.left)
    return (
      <main className={`${ui.page} ${ui.stack}`} data-testid="lobby">
        <h1 className={ui.h1}>Lobby</h1>
        <p>Hello {lobby.you.display_name}.</p>
        <p role="status" data-testid="lobby-status">
          {lobby.message}
        </p>
        <p>
          Starts {lobby.start_local} ({utcText(lobby.start_at)}). {lobby.in_lobby} in the lobby.
        </p>
        {lobby.room_note && (
          <p className={`${ui.badge} ${ui.badgeWarn}`}>
            Room: {lobby.room_mode} — {lobby.room_note}
          </p>
        )}
        {pt && (
          <GuestRoom
            participantToken={pt}
            status={lobby.status}
            role={lobby.you.role}
            onLeave={leave}
          />
        )}
        <button type="button" className={`${ui.button} ${ui.secondary}`} onClick={leave}>
          Leave
        </button>
      </main>
    );
  if (!details)
    return (
      <main className={`${ui.page} ${ui.narrow}`}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );

  return (
    <main className={`${ui.page} ${ui.narrow} ${ui.stack}`}>
      <p className={ui.hint}>{details.business_name}</p>
      <h1 className={ui.h1}>{details.demo.name}</h1>
      <p>
        <strong>{details.start_local}</strong> ({utcText(details.start_at)}) ·{" "}
        {details.demo.duration_minutes} minutes
      </p>
      <section className={ui.card} aria-labelledby="before-h">
        <h2 id="before-h" className={ui.h2}>
          Before you join
        </h2>
        <p data-testid="ai-disclosure">{details.disclosure}</p>
        <p data-testid="recording-policy">
          {details.recording ? "This session is recorded." : "This session is not recorded."}{" "}
          {details.transcription ? "It is transcribed." : "It is not transcribed."}
        </p>
        <p className={ui.hint} data-testid="privacy-notice">
          {details.privacy_notice}
        </p>
      </section>
      <form className={`${ui.card} ${ui.form}`} onSubmit={join} aria-label="Join">
        <label className={ui.field}>
          <span className={ui.label}>Your name (shown to the host)</span>
          <input
            className={ui.input}
            name="display_name"
            required
            maxLength={60}
            autoComplete="name"
          />
        </label>
        {details.registration === "name_email" && (
          <label className={ui.field}>
            <span className={ui.label}>Email</span>
            <input className={ui.input} name="email" type="email" required autoComplete="email" />
          </label>
        )}
        <label className={ui.row}>
          <input type="checkbox" name="consent" required />I understand the host is an AI assistant
          and have read the notice above.
        </label>
        <button type="submit" className={ui.button}>
          {lobby?.you.left ? "Rejoin" : "Join the lobby"}
        </button>
        <p className={ui.hint}>
          The lobby opens {new Date(details.lobby_opens_at).toLocaleTimeString()} (
          {utcText(details.lobby_opens_at)}).
        </p>
      </form>
      {details.can_manage_booking && (
        <section className={ui.card} aria-labelledby="manage-h">
          <h2 id="manage-h" className={ui.h2}>
            Change your booking
          </h2>
          {details.reschedule_slots.length > 0 && (
            <label className={ui.field}>
              <span className={ui.label}>Move to another time</span>
              <select
                className={ui.input}
                defaultValue=""
                onChange={(e) => e.target.value && reschedule(e.target.value)}
              >
                <option value="">Pick a new time…</option>
                {details.reschedule_slots
                  .filter((s) => s.start_at !== details.start_at)
                  .map((s) => (
                    <option key={s.start_at} value={s.start_at}>
                      {s.label}
                    </option>
                  ))}
              </select>
            </label>
          )}
          <button type="button" className={`${ui.button} ${ui.secondary}`} onClick={cancelBooking}>
            Cancel my booking
          </button>
        </section>
      )}
      {notice && <p role="status">{notice}</p>}
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
    </main>
  );
}
