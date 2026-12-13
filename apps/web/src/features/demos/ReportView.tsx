"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { type FormEvent, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { canWriteLeads } from "@/features/leads/types";
import { useSession } from "@/features/session/SessionProvider";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { canScheduleDemos, sessionStatusText, utcText } from "./format";
import {
  actionSummary,
  costText,
  durationText,
  FEATURE_NAMES,
  OUTCOMES,
  type Outcome,
  outcomeText,
  type ReportEnvelope,
  type ReportQuestion,
} from "./report";
import type { SessionStatus } from "./types";

function Questions({ items, empty }: { items: ReportQuestion[]; empty: string }) {
  if (items.length === 0) return <p className={ui.hint}>{empty}</p>;
  return (
    <ul className={ui.stack}>
      {items.map((q, i) => (
        <li key={`${q.asked_at}-${i}`}>
          <strong>{q.text}</strong>
          {q.for_presenter ? (
            <p className={ui.hint}>Asked while a person was presenting.</p>
          ) : q.abstained ? (
            <p className={ui.hint}>The AI did not know, and said so.</p>
          ) : q.answer ? (
            <p>
              {q.answer}
              {q.sources.length > 0 && (
                <span className={ui.hint}> — from {q.sources.join(", ")}</span>
              )}
            </p>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

export function ReportView() {
  const { id } = useParams<{ id: string }>();
  const { activeTenantId, activeMembership } = useSession();
  const data = useTenantData<ReportEnvelope>(activeTenantId, `/api/v1/demo-sessions/${id}/report`);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const canEdit = canScheduleDemos(activeMembership?.role);
  const canCrm = canWriteLeads(activeMembership?.role);

  if (!data.result) return <main className={ui.page}>Loading the report…</main>;
  if (!data.result.ok)
    return (
      <main className={`${ui.page} ${ui.stack}`}>
        <Link className={ui.link} href={`/demo-sessions/${id}`}>
          Back to the session
        </Link>
        <p role="alert">{data.result.error.message}</p>
      </main>
    );
  const env = data.result.data;
  const r = env.report;
  const outcome = env.edited?.outcome ?? r.outcome;

  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const summary = String(f.get("summary") ?? "").trim();
    setBusy(true);
    const res = await apiRequest("PATCH", `/api/v1/demo-sessions/${id}/report`, {
      tenantId: activeTenantId,
      body: { outcome: f.get("outcome"), ...(summary ? { summary } : {}) },
    });
    setBusy(false);
    setMsg(res.ok ? "Your correction is saved next to the generated report." : res.error.message);
    data.reload();
  }

  async function approve() {
    setBusy(true);
    const res = await apiRequest("POST", `/api/v1/demo-sessions/${id}/report/approve-crm`, {
      tenantId: activeTenantId,
      body: {},
    });
    setBusy(false);
    setMsg(res.ok ? "Added to the lead's timeline with a follow-up task." : res.error.message);
    data.reload();
  }

  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <Link className={ui.link} href={`/demo-sessions/${id}`}>
        Back to the session
      </Link>
      <h1 className={ui.h1}>Demo report</h1>

      <section className={`${ui.card} ${ui.stack}`} aria-labelledby="summary-h">
        <h2 id="summary-h" className={ui.h2}>
          Summary
        </h2>
        <p className={ui.row}>
          <span className={ui.badge}>{sessionStatusText(r.status as SessionStatus)}</span>
          <span className={ui.badge}>{durationText(r.duration_minutes)}</span>
          <span className={ui.badge} data-testid="report-outcome">
            {outcomeText(outcome)}
            {env.edited?.outcome ? " (corrected)" : ""}
          </span>
        </p>
        <p className={ui.hint}>{utcText(r.date)}</p>
        <p data-testid="report-participants">
          {r.participants.joined === 0
            ? "Nobody joined."
            : `${r.participants.joined} joined: ${r.participants.attendees} attendee(s), ${r.participants.observers} observer(s).`}
        </p>
        {env.edited?.summary && (
          <p>
            <strong>Your note:</strong> {env.edited.summary}
          </p>
        )}
        {r.topics.length > 0 && <p>Topics: {r.topics.join(", ")}</p>}
      </section>

      <section className={`${ui.card} ${ui.stack}`} aria-labelledby="flow-h">
        <h2 id="flow-h" className={ui.h2}>
          What was shown
        </h2>
        {r.sections.length === 0 ? (
          <p className={ui.hint}>No steps were shown.</p>
        ) : (
          <ol>
            {r.sections.map((s) => (
              <li key={`${s.index}-${s.shown_at}`}>
                {s.title} <span className={ui.hint}>({Math.round(s.seconds / 60)} min)</span>
              </li>
            ))}
          </ol>
        )}
        {r.browser_actions.length > 0 && (
          <>
            <h3 className={ui.h2}>In the product</h3>
            <ul data-testid="report-actions">
              {r.browser_actions.map((a, i) => (
                <li key={`${a.at}-${i}`}>{actionSummary(a)}</li>
              ))}
            </ul>
          </>
        )}
      </section>

      <section className={`${ui.card} ${ui.stack}`} aria-labelledby="q-h">
        <h2 id="q-h" className={ui.h2}>
          Questions ({r.questions.length})
        </h2>
        <Questions items={r.questions} empty="No questions were asked." />
        <h3 className={ui.h2}>Needs a person</h3>
        <Questions items={r.unanswered} empty="Every question got an answer." />
        {r.objections.length > 0 && (
          <>
            <h3 className={ui.h2}>Possible objections</h3>
            <Questions items={r.objections} empty="" />
          </>
        )}
      </section>

      {r.issues.length > 0 && (
        <section className={`${ui.card} ${ui.stack}`} aria-labelledby="issues-h">
          <h2 id="issues-h" className={ui.h2}>
            Issues
          </h2>
          <ul>
            {r.issues.map((x, i) => (
              <li key={`${x.at}-${i}`}>
                {x.type} <span className={ui.hint}>{utcText(x.at)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className={`${ui.card} ${ui.stack}`} aria-labelledby="usage-h">
        <h2 id="usage-h" className={ui.h2}>
          Usage
        </h2>
        {r.usage.events.length === 0 ? (
          <p className={ui.hint}>Nothing was used: the session did not run.</p>
        ) : (
          <table className={ui.table}>
            <thead>
              <tr>
                <th scope="col">What</th>
                <th scope="col">Amount</th>
                <th scope="col">Mode</th>
                <th scope="col">Charge</th>
              </tr>
            </thead>
            <tbody>
              {r.usage.events.map((u) => (
                <tr key={u.feature}>
                  <td>{FEATURE_NAMES[u.feature] ?? u.feature}</td>
                  <td>
                    {u.quantity} {u.unit}
                    {u.quantity === 1 ? "" : "s"}
                  </td>
                  <td>{u.mode}</td>
                  <td>{costText(u.customer_charge_minor, r.usage.currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p data-testid="report-charge">
          Total: <strong>{costText(r.usage.customer_charge_minor, r.usage.currency)}</strong>{" "}
          <span className={ui.hint}>
            (provider cost {costText(r.usage.estimated_cost_minor, r.usage.currency)}; prototype
            rate card {r.usage.rate_card_version}, nothing is billed)
          </span>
        </p>
      </section>

      <section className={`${ui.card} ${ui.stack}`} aria-labelledby="crm-h">
        <h2 id="crm-h" className={ui.h2}>
          Next step
        </h2>
        <p>{env.edited?.summary ?? r.crm.suggested_activity}</p>
        <p>
          Task: {r.crm.suggested_task.title}{" "}
          <span className={ui.hint}>due {utcText(r.crm.suggested_task.due_at)}</span>
        </p>
        {r.crm.approved ? (
          <p className={ui.badge} data-testid="crm-approved">
            Added to the lead
          </p>
        ) : (
          canCrm && (
            <button className={ui.button} type="button" disabled={busy} onClick={approve}>
              Add to the lead&apos;s timeline
            </button>
          )
        )}
      </section>

      {canEdit && (
        <form className={`${ui.card} ${ui.stack}`} onSubmit={save} aria-labelledby="fix-h">
          <h2 id="fix-h" className={ui.h2}>
            Correct the report
          </h2>
          <p className={ui.hint}>Your correction is kept next to what was generated.</p>
          <label className={ui.field}>
            <span className={ui.label}>Outcome</span>
            <select className={ui.input} name="outcome" defaultValue={outcome}>
              {OUTCOMES.map(([v, l]) => (
                <option key={v} value={v as Outcome}>
                  {l}
                </option>
              ))}
            </select>
          </label>
          <label className={ui.field}>
            <span className={ui.label}>Note for the lead&apos;s timeline</span>
            <textarea
              className={ui.input}
              name="summary"
              maxLength={2000}
              rows={3}
              defaultValue={env.edited?.summary ?? ""}
            />
          </label>
          <button className={ui.button} type="submit" disabled={busy}>
            Save correction
          </button>
        </form>
      )}
      {msg && <p role="status">{msg}</p>}
    </main>
  );
}
