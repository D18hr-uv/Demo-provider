"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { canSend, canSuppress, channelLabel, conversationStatusText } from "./format";
import { ModeBadge } from "./ModeBadge";
import type { Channel, Conversation } from "./types";

const START: { channel: Exclude<Channel, "webchat">; label: string }[] = [
  { channel: "email", label: "Email" },
  { channel: "whatsapp", label: "WhatsApp (simulated)" },
  { channel: "sms", label: "SMS (simulated)" },
  { channel: "linkedin", label: "LinkedIn (simulated)" },
  { channel: "voice", label: "Call (simulated)" },
];

export function LeadConversations({
  tenantId,
  leadId,
  role,
  suppressed,
  onChange,
}: {
  tenantId: string;
  leadId: string;
  role: string | undefined;
  suppressed: boolean;
  onChange: () => void;
}) {
  const router = useRouter();
  const list = useTenantData<Conversation[]>(tenantId, `/api/v1/conversations?lead_id=${leadId}`);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function open(channel: string) {
    setBusy(true);
    const r = await apiRequest<Conversation>("POST", "/api/v1/conversations", {
      tenantId,
      body: { lead_id: leadId, channel },
    });
    setBusy(false);
    if (!r.ok) return setError(r.error.message);
    router.push(`/conversations/${r.data.id}`);
  }

  async function optOut() {
    if (!window.confirm("Record an opt-out? Every queued and future message to this person stops."))
      return;
    setBusy(true);
    const r = await apiRequest("POST", "/api/v1/suppression", {
      tenantId,
      body: { lead_id: leadId, reason: "objection" },
    });
    setBusy(false);
    setError(r.ok ? null : r.error.message);
    list.reload();
    onChange();
  }

  return (
    <section className={ui.card} aria-labelledby="conv-h">
      <h2 id="conv-h" className={ui.h2}>
        Conversations
      </h2>
      {suppressed ? (
        <p className={ui.alert} role="status" data-testid="lead-opted-out">
          Opted out: outreach to this person is blocked on every channel.
        </p>
      ) : (
        canSend(role) && (
          <div className={ui.row}>
            {START.map((s) => (
              <button
                key={s.channel}
                type="button"
                className={s.channel === "email" ? ui.button : `${ui.button} ${ui.secondary}`}
                disabled={busy}
                onClick={() => open(s.channel)}
              >
                {s.label}
              </button>
            ))}
            {canSuppress(role) && (
              <>
                <span className={ui.spacer} />
                <button
                  type="button"
                  className={`${ui.button} ${ui.secondary}`}
                  disabled={busy}
                  onClick={optOut}
                >
                  Record opt-out
                </button>
              </>
            )}
          </div>
        )
      )}
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
      {list.result?.ok && list.result.data.length > 0 && (
        <ul className={ui.list}>
          {list.result.data.map((c) => (
            <li key={c.id}>
              <Link className={ui.link} href={`/conversations/${c.id}`}>
                {channelLabel(c.channel)}
              </Link>{" "}
              <ModeBadge mode={c.provider_mode} channel={c.channel} /> ·{" "}
              {conversationStatusText(c.status)}
              {c.last_message_preview ? ` · ${c.last_message_preview}` : ""}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
