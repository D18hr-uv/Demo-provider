"use client";

import Link from "next/link";
import { useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { useSession } from "@/features/session/SessionProvider";
import { useTenantData } from "@/lib/api/useTenantData";
import { channelLabel, conversationStatusText } from "./format";
import { ModeBadge } from "./ModeBadge";
import type { Conversation } from "./types";

export function ConversationsInbox() {
  const { activeTenantId } = useSession();
  const [filter, setFilter] = useState<"all" | "needs_human">("all");
  const path =
    filter === "all" ? "/api/v1/conversations" : "/api/v1/conversations?status=needs_human";
  const list = useTenantData<Conversation[]>(activeTenantId, path);

  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div className={ui.row}>
        <h1 className={ui.h1}>Conversations</h1>
        <span className={ui.spacer} />
        <label className={ui.row}>
          <span className={ui.hint}>Show</span>
          <select
            className={ui.input}
            value={filter}
            onChange={(e) => setFilter(e.target.value as "all" | "needs_human")}
            aria-label="Filter conversations"
          >
            <option value="all">All conversations</option>
            <option value="needs_human">Needs a person</option>
          </select>
        </label>
      </div>
      <p className={ui.hint}>
        Email goes to the local Mailpit test inbox. WhatsApp, SMS, LinkedIn and calls are simulated:
        nothing is sent.
      </p>
      {list.result === null ? (
        <p className={ui.muted}>Loading…</p>
      ) : !list.result.ok ? (
        <p className={ui.alert} role="alert">
          {list.result.error.message}
        </p>
      ) : list.result.data.length === 0 ? (
        <p className={ui.muted}>
          {filter === "all"
            ? "No conversations yet. Open a lead and start an email, or turn on the website chat."
            : "Nobody is waiting for a person."}
        </p>
      ) : (
        <div className={ui.tableWrap}>
          <table className={ui.table}>
            <thead>
              <tr>
                <th>With</th>
                <th>Channel</th>
                <th>Status</th>
                <th>Last message</th>
              </tr>
            </thead>
            <tbody>
              {list.result.data.map((c) => (
                <tr key={c.id}>
                  <td>
                    <Link className={ui.link} href={`/conversations/${c.id}`}>
                      {c.contact_name ?? c.visitor_label ?? "Unknown"}
                    </Link>
                    {c.suppressed && (
                      <>
                        {" "}
                        <span className={`${ui.badge} ${ui.badgeDeny}`}>Opted out</span>
                      </>
                    )}
                  </td>
                  <td>
                    {channelLabel(c.channel)}{" "}
                    <ModeBadge mode={c.provider_mode} channel={c.channel} />
                  </td>
                  <td>
                    {conversationStatusText(c.status)}
                    {c.handling === "human" ? " · person handling" : ""}
                  </td>
                  <td className={ui.muted}>{c.last_message_preview ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </main>
  );
}
