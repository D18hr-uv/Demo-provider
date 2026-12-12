"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import ui from "@/components/ui/ui.module.css";
import { useSession } from "@/features/session/SessionProvider";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { Composer } from "./Composer";
import {
  canSend,
  channelLabel,
  conversationStatusText,
  intentText,
  isInFlight,
  reasonText,
  senderLabel,
  statusText,
} from "./format";
import { ModeBadge } from "./ModeBadge";
import type { Conversation, Message } from "./types";

function SimulateReply({
  tenantId,
  conversationId,
  onDone,
}: {
  tenantId: string;
  conversationId: string;
  onDone: () => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const text = String(new FormData(form).get("text") ?? "");
    setBusy(true);
    const r = await apiRequest("POST", `/api/v1/conversations/${conversationId}/simulate-reply`, {
      tenantId,
      body: { text },
    });
    setBusy(false);
    if (!r.ok) return setError(r.error.message);
    setError(null);
    form.reset();
    onDone();
  }

  return (
    <section className={ui.card} aria-labelledby="sim-h">
      <h2 id="sim-h" className={ui.h2}>
        Simulate a prospect reply
      </h2>
      <p className={ui.hint}>
        Local test only: the reply goes through the same signed inbound path a real mail provider
        would use. Try &quot;Sounds good, tell me more&quot; or &quot;STOP&quot;.
      </p>
      <form className={ui.row} onSubmit={submit} aria-label="Simulate reply">
        <input
          className={ui.input}
          name="text"
          required
          maxLength={5000}
          aria-label="Reply text"
          placeholder="Prospect's reply"
        />
        <button className={ui.button} disabled={busy}>
          Receive reply
        </button>
      </form>
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

export function ConversationThread() {
  const { id } = useParams<{ id: string }>();
  const { activeTenantId, activeMembership } = useSession();
  const conv = useTenantData<Conversation>(activeTenantId, `/api/v1/conversations/${id}`);
  const messages = useTenantData<Message[]>(activeTenantId, `/api/v1/conversations/${id}/messages`);
  const [error, setError] = useState<string | null>(null);
  const live =
    (messages.result?.ok && isInFlight(messages.result.data)) ||
    (conv.result?.ok && conv.result.data.channel === "webchat");
  const { reload: reloadMessages } = messages;
  const { reload: reloadConv } = conv;

  useEffect(() => {
    if (!live) return;
    const t = setInterval(() => {
      reloadMessages();
      reloadConv();
    }, 2000);
    return () => clearInterval(t);
  }, [live, reloadMessages, reloadConv]);

  if (!activeTenantId || conv.result === null) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  }
  if (!conv.result.ok) {
    return (
      <main className={ui.page}>
        <p className={ui.alert} role="alert">
          {conv.result.status === 404
            ? "This conversation was not found in the current workspace."
            : conv.result.error.message}
        </p>
        <Link href="/conversations">Back to conversations</Link>
      </main>
    );
  }
  const c = conv.result.data;
  const sender = canSend(activeMembership?.role);
  function refresh() {
    reloadConv();
    reloadMessages();
  }

  async function setHandling(handling: "agent" | "human") {
    const r = await apiRequest("PATCH", `/api/v1/conversations/${c.id}`, {
      tenantId: activeTenantId,
      body: { handling },
    });
    setError(r.ok ? null : r.error.message);
    refresh();
  }

  const msgs = messages.result?.ok ? messages.result.data : [];
  const hasSent = msgs.some(
    (m) => m.direction === "out" && (m.status === "delivered" || m.status === "submitted"),
  );

  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div className={ui.row}>
        <div>
          <h1 className={ui.h1}>{c.contact_name ?? c.visitor_label ?? "Conversation"}</h1>
          <p className={ui.muted}>
            {channelLabel(c.channel)} · {conversationStatusText(c.status)} ·{" "}
            {c.handling === "human" ? "a person is handling this" : "AI assistant handling"}
            {c.visitor_email ? ` · ${c.visitor_email}` : ""}
          </p>
        </div>
        <span className={ui.spacer} />
        <ModeBadge mode={c.provider_mode} channel={c.channel} />
        {c.lead_id && (
          <Link className={ui.link} href={`/leads/${c.lead_id}`}>
            Open lead
          </Link>
        )}
        {sender && (
          <button
            type="button"
            className={`${ui.button} ${ui.secondary}`}
            onClick={() => setHandling(c.handling === "human" ? "agent" : "human")}
          >
            {c.handling === "human" ? "Hand back to AI" : "Take over"}
          </button>
        )}
      </div>
      {c.suppressed && (
        <p className={ui.alert} role="alert" data-testid="opted-out">
          Opted out: this person asked not to be contacted. Nothing will be sent.
        </p>
      )}
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
      <section className={ui.card} aria-labelledby="thread-h">
        <h2 id="thread-h" className={ui.h2}>
          Messages
        </h2>
        {msgs.length === 0 ? (
          <p className={ui.muted}>No messages yet.</p>
        ) : (
          <ol className={ui.list} data-testid="thread">
            {msgs.map((m) => (
              <li key={m.id} data-testid="thread-message">
                <p className={ui.hint}>
                  <strong>{senderLabel(m)}</strong> · {m.direction === "in" ? "received" : "sent"}{" "}
                  {new Date(m.created_at).toLocaleString()} ·{" "}
                  <span data-testid="message-status">{statusText(m.status)}</span>
                  {m.intent ? ` · ${intentText(m.intent)}` : ""}
                  {m.error_code ? ` · ${reasonText(m.error_code)}` : ""}
                </p>
                {m.subject && <p>Subject: {m.subject}</p>}
                <pre className={ui.quote}>{m.body}</pre>
              </li>
            ))}
          </ol>
        )}
      </section>
      {sender && c.status !== "closed" && (
        <Composer tenantId={activeTenantId} conversation={c} onSent={refresh} />
      )}
      {sender && c.channel === "email" && hasSent && !c.suppressed && (
        <SimulateReply tenantId={activeTenantId} conversationId={c.id} onDone={refresh} />
      )}
    </main>
  );
}
