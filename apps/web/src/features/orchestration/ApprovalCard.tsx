"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { actionTitle, expiresIn, reasonText, shortHash } from "./format";
import type { Approval } from "./types";

const FIELD_LABEL: Record<string, string> = {
  subject: "Subject",
  body: "Message",
  starts_at: "Starts at (ISO time)",
  duration_min: "Length (minutes)",
};

type Mode = "view" | "reject" | "edit";

export function ApprovalCard({
  tenantId,
  approval,
  canDecide,
  onDone,
  showRunLink = true,
}: {
  tenantId: string;
  approval: Approval;
  canDecide: boolean;
  onDone: () => void;
  showRunLink?: boolean;
}) {
  const [mode, setMode] = useState<Mode>("view");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const a = approval;
  const preview = Object.entries(a.input).filter(([k]) => k !== "lead_id");

  async function call(path: string, body: unknown): Promise<boolean> {
    setBusy(true);
    const r = await apiRequest<Approval>("POST", `/api/v1/approvals/${a.id}/${path}`, {
      tenantId,
      body,
    });
    setBusy(false);
    if (!r.ok) {
      setError(r.error.message);
      return false;
    }
    setError(null);
    setMode("view");
    onDone();
    return true;
  }

  function reject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const reason = new FormData(event.currentTarget).get("reason");
    void call("reject", { reason });
  }

  function revise(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const changes: Record<string, unknown> = {};
    for (const key of a.revisable) {
      const value = String(form.get(key) ?? "");
      if (value !== String(a.input[key] ?? "")) {
        changes[key] = key === "duration_min" ? Number(value) : value;
      }
    }
    if (Object.keys(changes).length === 0) {
      setError("Change something before resubmitting.");
      return;
    }
    void call("revise", { changes });
  }

  return (
    <article
      className={`${ui.card} ${ui.stack}`}
      aria-label={`Approval: ${actionTitle(a)}`}
      data-testid="approval-card"
    >
      <div className={ui.row}>
        <h3 className={ui.h3}>{actionTitle(a)}</h3>
        <span className={ui.badgeWarn}>{a.provider_mode}</span>
        <span className={ui.spacer} />
        <span className={ui.hint}>Expires {expiresIn(a.expires_at)}</span>
      </div>
      <p className={ui.hint}>
        Requested by {a.agent_name || "an agent"} (version {a.agent_version})
        {a.lead_id && (
          <>
            {" "}
            for <Link href={`/leads/${a.lead_id}`}>{a.lead_name ?? "the lead"}</Link>
          </>
        )}
        {showRunLink && (
          <>
            {" · "}
            <Link href={`/runs/${a.run_id}`}>Open run</Link>
          </>
        )}
      </p>
      <p>
        <span className={ui.badgeWarn}>Policy: needs approval</span>{" "}
        <span className={ui.hint}>
          {reasonText(a.policy.reason_codes)} · {a.risk_class?.replaceAll("_", " ")} · policy{" "}
          {a.policy.policy_version}
        </span>
      </p>
      {a.provider_mode === "SIMULATED" && (
        <p className={ui.hint}>
          Simulated: approving records what would be sent. Nothing leaves this computer.
        </p>
      )}
      {a.provider_mode === "LOCAL" && a.tool_name === "email.send" && (
        <p className={ui.hint}>
          Local: approving sends a real email to the Mailpit test inbox on this computer. An opt-out
          footer (&quot;Reply STOP to opt out&quot;) is added, and the opt-out list is checked again
          just before sending.
        </p>
      )}
      <dl className={ui.stack} data-testid="approval-preview">
        {preview.map(([key, value]) => (
          <div key={key}>
            <dt className={ui.label}>{FIELD_LABEL[key] ?? key}</dt>
            <dd style={{ whiteSpace: "pre-wrap", margin: 0 }}>{String(value)}</dd>
          </div>
        ))}
      </dl>
      <p className={ui.hint} title={a.payload_hash}>
        Exact action fingerprint {shortHash(a.payload_hash)} — any edit creates a new one and needs
        a fresh approval.
      </p>
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
      {canDecide && a.status === "pending" && mode === "view" && (
        <div className={ui.row}>
          <button
            type="button"
            className={ui.button}
            disabled={busy}
            onClick={() => void call("approve", { payload_hash: a.payload_hash })}
          >
            Approve
          </button>
          <button
            type="button"
            className={`${ui.button} ${ui.secondary}`}
            disabled={busy}
            onClick={() => setMode("reject")}
          >
            Reject
          </button>
          {a.revisable.length > 0 && (
            <button
              type="button"
              className={`${ui.button} ${ui.secondary}`}
              disabled={busy}
              onClick={() => setMode("edit")}
            >
              Edit and resubmit
            </button>
          )}
        </div>
      )}
      {mode === "reject" && (
        <form className={ui.form} onSubmit={reject} aria-label="Reject approval">
          <div className={ui.field}>
            <label className={ui.label} htmlFor={`reason-${a.id}`}>
              Reason for rejecting
            </label>
            <input
              id={`reason-${a.id}`}
              name="reason"
              className={ui.input}
              required
              minLength={5}
            />
          </div>
          <div className={ui.row}>
            <button type="submit" className={ui.button} disabled={busy}>
              Reject action
            </button>
            <button
              type="button"
              className={`${ui.button} ${ui.secondary}`}
              onClick={() => setMode("view")}
            >
              Back
            </button>
          </div>
        </form>
      )}
      {mode === "edit" && (
        <form className={ui.form} onSubmit={revise} aria-label="Edit action">
          {a.revisable.map((key) => (
            <div className={ui.field} key={key}>
              <label className={ui.label} htmlFor={`${key}-${a.id}`}>
                {FIELD_LABEL[key] ?? key}
              </label>
              {key === "body" ? (
                <textarea
                  id={`${key}-${a.id}`}
                  name={key}
                  className={ui.input}
                  rows={8}
                  defaultValue={String(a.input[key] ?? "")}
                />
              ) : (
                <input
                  id={`${key}-${a.id}`}
                  name={key}
                  className={ui.input}
                  defaultValue={String(a.input[key] ?? "")}
                />
              )}
            </div>
          ))}
          <div className={ui.row}>
            <button type="submit" className={ui.button} disabled={busy}>
              Resubmit for approval
            </button>
            <button
              type="button"
              className={`${ui.button} ${ui.secondary}`}
              onClick={() => setMode("view")}
            >
              Back
            </button>
          </div>
        </form>
      )}
    </article>
  );
}
