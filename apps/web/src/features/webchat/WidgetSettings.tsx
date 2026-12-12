"use client";

import Link from "next/link";
import { useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { canConfigureChat } from "@/features/conversations/format";
import type { ChatWidgetSettings } from "@/features/conversations/types";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";

export function WidgetSettings({
  tenantId,
  businessId,
  role,
}: {
  tenantId: string;
  businessId: string;
  role: string | undefined;
}) {
  const path = `/api/v1/businesses/${businessId}/chat-widget`;
  const widget = useTenantData<ChatWidgetSettings>(tenantId, path);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function toggle(enabled: boolean) {
    setBusy(true);
    const r = await apiRequest<ChatWidgetSettings>("PUT", path, { tenantId, body: { enabled } });
    setBusy(false);
    setError(r.ok ? null : r.error.message);
    widget.reload();
  }

  const w = widget.result?.ok ? widget.result.data : null;
  return (
    <section className={ui.card} aria-labelledby="widget-h">
      <h2 id="widget-h" className={ui.h2}>
        Website chat
      </h2>
      <p className={ui.hint}>
        A chat assistant for your website. It tells visitors they are talking to an AI, shows a
        privacy notice, answers only from approved knowledge, and hands over to a person on request.
        Chats are deleted after 30 days without activity. Runs locally (LOCAL).
      </p>
      {w === null ? (
        <p className={ui.muted}>Loading…</p>
      ) : (
        <div className={ui.row}>
          <span className={w.enabled ? `${ui.badge} ${ui.badgeAllow}` : ui.badge}>
            {w.enabled ? "On" : "Off"}
          </span>
          {w.enabled && w.public_path && (
            <Link
              className={ui.link}
              href={w.public_path}
              target="_blank"
              data-testid="widget-link"
            >
              Open the chat widget
            </Link>
          )}
          <span className={ui.spacer} />
          {canConfigureChat(role) && (
            <button
              type="button"
              className={w.enabled ? `${ui.button} ${ui.secondary}` : ui.button}
              disabled={busy}
              onClick={() => toggle(!w.enabled)}
            >
              {w.enabled ? "Turn off website chat" : "Turn on website chat"}
            </button>
          )}
        </div>
      )}
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
