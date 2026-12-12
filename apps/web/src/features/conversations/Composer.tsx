"use client";

import { useEffect, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { modeLabel, reasonText } from "./format";
import type { Conversation, Draft, Message, Preview } from "./types";

export function Composer({
  tenantId,
  conversation,
  onSent,
}: {
  tenantId: string;
  conversation: Conversation;
  onSent: () => void;
}) {
  const c = conversation;
  const isEmail = c.channel === "email";
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!isEmail) return;
    let cancelled = false;
    apiRequest<Draft>("GET", `/api/v1/conversations/${c.id}/draft`, { tenantId }).then((r) => {
      if (cancelled || !r.ok) return;
      setSubject((s) => s || r.data.subject || "");
      setBody((b) => b || r.data.body);
    });
    return () => {
      cancelled = true;
    };
  }, [c.id, isEmail, tenantId]);

  const payload = () => ({ subject: isEmail ? subject : undefined, body });

  async function showPreview() {
    setBusy(true);
    const r = await apiRequest<Preview>("POST", `/api/v1/conversations/${c.id}/preview`, {
      tenantId,
      body: payload(),
    });
    setBusy(false);
    if (!r.ok) return setError(r.error.message);
    setError(null);
    setPreview(r.data);
  }

  async function send() {
    setBusy(true);
    const r = await apiRequest<Message>("POST", `/api/v1/conversations/${c.id}/messages`, {
      tenantId,
      body: payload(),
    });
    setBusy(false);
    if (!r.ok) {
      setError(r.error.message);
      return;
    }
    setError(null);
    setPreview(null);
    setBody("");
    onSent();
  }

  if (c.suppressed) {
    return (
      <p className={ui.alert} role="alert" data-testid="composer-blocked">
        {reasonText("SUPPRESSED")}
      </p>
    );
  }

  return (
    <section className={ui.card} aria-labelledby="compose-h">
      <h2 id="compose-h" className={ui.h2}>
        {c.channel === "webchat" ? "Reply in chat" : "New message"}
      </h2>
      <p className={ui.hint}>
        To: {c.recipient ?? c.visitor_label ?? "—"} · {modeLabel(c.provider_mode, c.channel)}
      </p>
      <div className={ui.form}>
        {isEmail && (
          <div className={ui.field}>
            <label className={ui.label} htmlFor="msg-subject">
              Subject
            </label>
            <input
              id="msg-subject"
              className={ui.input}
              value={subject}
              maxLength={200}
              onChange={(e) => setSubject(e.target.value)}
            />
          </div>
        )}
        <div className={ui.field}>
          <label className={ui.label} htmlFor="msg-body">
            Message
          </label>
          <textarea
            id="msg-body"
            className={ui.input}
            rows={8}
            value={body}
            maxLength={5000}
            onChange={(e) => {
              setBody(e.target.value);
              setPreview(null);
            }}
          />
        </div>
        {error && (
          <p className={ui.alert} role="alert">
            {error}
          </p>
        )}
        {preview && (
          <div className={ui.card} data-testid="message-preview">
            <p className={ui.hint}>
              Preview · {modeLabel(preview.provider_mode, preview.channel)} · to {preview.to ?? "—"}{" "}
              · policy {preview.policy.outcome}
              {preview.policy.outcome !== "ALLOW" &&
                `: ${preview.policy.reason_codes.map(reasonText).join(" ")}`}
            </p>
            {preview.subject && <p>Subject: {preview.subject}</p>}
            <pre className={ui.quote}>{preview.text}</pre>
          </div>
        )}
        <div className={ui.row}>
          {isEmail && (
            <button
              type="button"
              className={`${ui.button} ${ui.secondary}`}
              disabled={busy || !body.trim()}
              onClick={showPreview}
            >
              Preview
            </button>
          )}
          <button
            type="button"
            className={ui.button}
            disabled={busy || !body.trim() || (isEmail && !subject.trim())}
            onClick={send}
          >
            {c.provider_mode === "SIMULATED" ? "Record simulated message" : "Send"}
          </button>
        </div>
      </div>
    </section>
  );
}
