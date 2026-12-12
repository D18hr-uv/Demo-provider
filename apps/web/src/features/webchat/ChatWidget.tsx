"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";

type Config = {
  business_name: string;
  disclosure: string;
  privacy_notice: string;
  retention_days: number;
};
type ChatMessage = {
  id: string;
  direction: "in" | "out";
  sender_type: string;
  body: string;
  created_at: string | null;
};

function who(m: ChatMessage): string {
  if (m.sender_type === "visitor") return "You";
  if (m.sender_type === "agent") return "AI assistant";
  if (m.sender_type === "human") return "Team member";
  return "Notice";
}

export function ChatWidget({ widgetKey }: { widgetKey: string }) {
  const base = `/api/v1/public/chat/${widgetKey}`;
  const [config, setConfig] = useState<Config | null>(null);
  const [missing, setMissing] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [handling, setHandling] = useState("agent");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [askHandoff, setAskHandoff] = useState(false);

  useEffect(() => {
    apiRequest<Config>("GET", base).then((r) => {
      if (r.ok) setConfig(r.data);
      else setMissing(true);
    });
  }, [base]);

  const headers = useCallback(
    (t: string): RequestInit => ({ headers: { "X-Chat-Session": t } }),
    [],
  );

  const load = useCallback(
    async (t: string) => {
      const r = await apiRequest<{ handling: string; messages: ChatMessage[] }>(
        "GET",
        `${base}/messages`,
        { init: headers(t) },
      );
      if (r.ok) {
        setMessages(r.data.messages);
        setHandling(r.data.handling);
      }
    },
    [base, headers],
  );

  useEffect(() => {
    if (!token) return;
    const t = setInterval(() => void load(token), 3000);
    return () => clearInterval(t);
  }, [token, load]);

  async function start() {
    setBusy(true);
    const r = await apiRequest<{ session_token: string }>("POST", `${base}/sessions`);
    setBusy(false);
    if (!r.ok) return setError(r.error.message);
    setToken(r.data.session_token);
    await load(r.data.session_token);
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    const form = event.currentTarget;
    const text = String(new FormData(form).get("text") ?? "");
    setBusy(true);
    const r = await apiRequest<ChatMessage[]>("POST", `${base}/messages`, {
      body: { text },
      init: headers(token),
    });
    setBusy(false);
    if (!r.ok) return setError(r.error.message);
    setError(null);
    form.reset();
    await load(token);
  }

  async function handoff(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    const data = new FormData(event.currentTarget);
    const name = String(data.get("name") ?? "").trim();
    const email = String(data.get("email") ?? "").trim();
    const r = await apiRequest("POST", `${base}/handoff`, {
      body: { name: name || null, email: email || null },
      init: headers(token),
    });
    if (!r.ok) return setError(r.error.message);
    setError(null);
    setAskHandoff(false);
    await load(token);
  }

  if (missing) {
    return (
      <main className={`${ui.page} ${ui.narrow}`}>
        <p className={ui.alert} role="alert">
          This chat is not available.
        </p>
      </main>
    );
  }
  if (!config) {
    return (
      <main className={`${ui.page} ${ui.narrow}`}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  }

  return (
    <main className={`${ui.page} ${ui.narrow} ${ui.stack}`}>
      <h1 className={ui.h1}>Chat with {config.business_name}</h1>
      <p className={`${ui.badge} ${ui.badgeWarn}`} data-testid="ai-disclosure">
        {config.disclosure}
      </p>
      <p className={ui.hint} data-testid="privacy-notice">
        {config.privacy_notice}
      </p>
      {!token ? (
        <button type="button" className={ui.button} disabled={busy} onClick={start}>
          Start chat
        </button>
      ) : (
        <>
          <ol className={ui.list} aria-label="Chat messages" data-testid="chat-messages">
            {messages.map((m) => (
              <li key={m.id}>
                <strong>{who(m)}:</strong> {m.body}
              </li>
            ))}
          </ol>
          {handling === "human" && (
            <p className={ui.muted} role="status">
              A person has been asked to reply. You can keep writing here.
            </p>
          )}
          <form className={ui.row} onSubmit={send} aria-label="Send chat message">
            <input
              className={ui.input}
              name="text"
              required
              maxLength={1000}
              aria-label="Your message"
              placeholder="Ask a question"
            />
            <button className={ui.button} disabled={busy}>
              Send
            </button>
          </form>
          {handling !== "human" &&
            (askHandoff ? (
              <form className={ui.form} onSubmit={handoff} aria-label="Talk to a person">
                <input
                  className={ui.input}
                  name="name"
                  maxLength={100}
                  placeholder="Your name (optional)"
                  aria-label="Your name"
                />
                <input
                  className={ui.input}
                  name="email"
                  type="email"
                  placeholder="Email (optional)"
                  aria-label="Your email"
                />
                <button className={ui.button}>Ask for a person</button>
              </form>
            ) : (
              <button
                type="button"
                className={`${ui.button} ${ui.secondary}`}
                onClick={() => setAskHandoff(true)}
              >
                Talk to a person
              </button>
            ))}
        </>
      )}
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
    </main>
  );
}
