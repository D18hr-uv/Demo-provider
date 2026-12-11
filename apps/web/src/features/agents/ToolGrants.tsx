"use client";

import { useState, type FormEvent } from "react";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { RISK_LABEL, type Agent, type Tool } from "./types";

type Props = { tenantId: string; agent: Agent; readOnly: boolean; onSaved: (a: Agent) => void };

export function ToolGrants({ tenantId, agent, readOnly, onSaved }: Props) {
  const tools = useTenantData<Tool[]>(tenantId, "/api/v1/tools");
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const granted = new Set(agent.grants.map((g) => g.tool_name));

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const grants = form.getAll("tool").map((name) => ({ tool_name: String(name) }));
    setBusy(true);
    const r = await apiRequest<Agent>("PUT", `/api/v1/agents/${agent.id}/grants`, {
      tenantId,
      body: { grants },
    });
    setBusy(false);
    if (!r.ok) {
      setMessage(r.error.message);
      return;
    }
    setMessage(null);
    onSaved(r.data);
  }

  return (
    <section className={ui.card} aria-labelledby="tools-h">
      <h2 id="tools-h" className={ui.h2}>
        Tools
      </h2>
      <p className={ui.hint}>
        The agent can see and use only the tools ticked here. Only people who manage agents can
        change this; an agent can never grant itself tools.
      </p>
      {message && (
        <p className={ui.alert} role="alert">
          {message}
        </p>
      )}
      {tools.result === null ? (
        <p className={ui.muted}>Loading…</p>
      ) : !tools.result.ok ? (
        <p className={ui.alert}>{tools.result.error.message}</p>
      ) : (
        <form onSubmit={onSubmit} className={ui.form} key={agent.current_version}>
          <fieldset disabled={readOnly || busy} className={ui.form}>
            <legend className={ui.label}>Granted tools</legend>
            <ul className={ui.checks}>
              {tools.result.data.map((t) => (
                <li key={t.name}>
                  <label className={ui.row}>
                    <input
                      type="checkbox"
                      name="tool"
                      value={t.name}
                      defaultChecked={granted.has(t.name)}
                    />
                    <code>{t.name}</code>
                    <span
                      className={`${ui.badge} ${
                        t.risk_class === "read_only"
                          ? ui.badgeAllow
                          : t.risk_class === "external_side_effect"
                            ? ui.badgeDeny
                            : ""
                      }`}
                    >
                      {RISK_LABEL[t.risk_class]}
                    </span>
                    <span className={ui.hint}>{t.description}</span>
                  </label>
                </li>
              ))}
            </ul>
            {!readOnly && (
              <div>
                <button className={ui.button}>Save tools</button>
              </div>
            )}
          </fieldset>
        </form>
      )}
    </section>
  );
}
