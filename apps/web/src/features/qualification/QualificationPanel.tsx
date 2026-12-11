"use client";

import { useState, type FormEvent } from "react";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import {
  evidenceLink,
  formatDate,
  formatValue,
  missingSummary,
  RESULT_LABEL,
  resultLabel,
  scoreHeadline,
  statusText,
} from "./explain";
import type { Result, Score } from "./types";

const RESULT_CLASS: Record<Result, string> = {
  qualified: ui.badgeAllow,
  needs_research: ui.badgeWarn,
  not_qualified: ui.badge,
  excluded: ui.badgeDeny,
};

function OverrideForm({
  tenantId,
  score,
  onDone,
}: {
  tenantId: string;
  score: Score;
  onDone: () => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const choices = (["qualified", "needs_research", "not_qualified", "excluded"] as const).filter(
    (r) => r !== score.effective_result,
  );

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    const r = await apiRequest<Score>(
      "POST",
      `/api/v1/leads/${score.lead_id}/scores/${score.id}/override`,
      { tenantId, body: { result: form.get("result"), reason: form.get("reason") } },
    );
    setBusy(false);
    if (!r.ok) {
      setError(r.error.message);
      return;
    }
    setError(null);
    onDone();
  }

  return (
    <form className={ui.form} onSubmit={submit} aria-label="Override qualification">
      <h3 className={ui.h3}>Override the result</h3>
      <p className={ui.hint}>
        The computed score is kept. Your decision and reason are recorded on the timeline.
      </p>
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
      <div className={ui.grid2}>
        <div className={ui.field}>
          <label className={ui.label} htmlFor="override-result">
            New result
          </label>
          <select id="override-result" name="result" className={ui.input}>
            {choices.map((r) => (
              <option key={r} value={r}>
                {RESULT_LABEL[r]}
              </option>
            ))}
          </select>
        </div>
        <div className={ui.field}>
          <label className={ui.label} htmlFor="override-reason">
            Reason (at least 10 characters)
          </label>
          <textarea
            id="override-reason"
            name="reason"
            className={ui.input}
            required
            minLength={10}
            maxLength={1000}
            rows={2}
          />
        </div>
      </div>
      <div>
        <button className={ui.button} disabled={busy}>
          Record override
        </button>
      </div>
    </form>
  );
}

export function QualificationPanel({
  tenantId,
  leadId,
  canQualify,
  canOverride,
  onChanged,
}: {
  tenantId: string;
  leadId: string;
  canQualify: boolean;
  canOverride: boolean;
  onChanged: () => void;
}) {
  const scores = useTenantData<Score[]>(tenantId, `/api/v1/leads/${leadId}/scores`);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function qualify() {
    setBusy(true);
    const r = await apiRequest<Score>("POST", `/api/v1/leads/${leadId}/qualify`, { tenantId });
    setBusy(false);
    setError(r.ok ? null : r.error.message);
    scores.reload();
    onChanged();
  }

  const history = scores.result?.ok ? scores.result.data : [];
  const s = history[0];
  const missing = s ? missingSummary(s) : null;
  const override = s?.overrides[s.overrides.length - 1];
  return (
    <section className={ui.card} aria-labelledby="qualification-h">
      <div className={ui.row}>
        <h2 id="qualification-h" className={ui.h2}>
          Qualification
        </h2>
        <span className={ui.spacer} />
        {canQualify && (
          <button className={ui.button} onClick={qualify} disabled={busy}>
            {s ? "Re-score" : "Qualify"}
          </button>
        )}
      </div>
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
      {scores.result === null ? (
        <p className={ui.muted}>Loading…</p>
      ) : !s ? (
        <p className={ui.muted}>
          Not scored yet. Run research first, then qualify against the business&apos;s ideal
          customer profile.
        </p>
      ) : (
        <div className={ui.stack} data-testid="score">
          <div className={ui.row}>
            <strong data-testid="score-headline">{scoreHeadline(s)}</strong>
            <span className={RESULT_CLASS[s.effective_result]} data-testid="score-result">
              {resultLabel(s.effective_result)}
            </span>
          </div>
          <p className={ui.hint}>
            Threshold {s.qualify_threshold ?? "—"} · scored {formatDate(s.created_at)} · evidence as
            of {formatDate(s.as_of)} · {s.engine_version}
          </p>
          {override && (
            <p className={ui.muted} data-testid="score-override">
              {override.carried_from_score_id
                ? `Override kept from an earlier score: ${resultLabel(override.result)} (computed result is now ${resultLabel(s.result)})`
                : `Overridden from ${resultLabel(override.from_result)} to ${resultLabel(override.result)}`}
              : “{override.reason}”
            </p>
          )}
          {s.evidence_changed && (
            <p className={ui.alert} role="status" data-testid="score-stale">
              Evidence has changed since this score was calculated. Re-score to update it.
            </p>
          )}
          {missing && (
            <p className={ui.muted} data-testid="score-missing">
              {missing}
            </p>
          )}
          <div className={ui.tableWrap}>
            <table className={ui.table} data-testid="score-criteria">
              <thead>
                <tr>
                  <th>Criterion</th>
                  <th>Points</th>
                  <th>Status</th>
                  <th>Why</th>
                  <th>Evidence</th>
                </tr>
              </thead>
              <tbody>
                {s.criteria.map((c) => (
                  <tr key={c.code}>
                    <td>{c.label}</td>
                    <td>
                      {c.points.toFixed(1)} / {c.weight}
                    </td>
                    <td>{statusText(c.status)}</td>
                    <td>{c.explanation}</td>
                    <td>
                      {c.evidence.length === 0
                        ? "—"
                        : c.evidence.map((e) => {
                            const link = evidenceLink(e.source_uri);
                            const label = formatValue(e.fact_key, e.value);
                            return (
                              <div key={e.item_id} className={ui.hint}>
                                {link ? (
                                  <a
                                    className={ui.link}
                                    href={link}
                                    rel="noreferrer noopener"
                                    target="_blank"
                                  >
                                    {label}
                                  </a>
                                ) : (
                                  label
                                )}{" "}
                                · {e.observed_at ? `dated ${formatDate(e.observed_at)}` : "undated"}
                                {e.retrieved_at ? ` · retrieved ${formatDate(e.retrieved_at)}` : ""}
                                {` · confidence ${e.confidence.toFixed(2)}`}
                              </div>
                            );
                          })}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {s.exclusions.length > 0 && (
            <div>
              <h3 className={ui.h3}>Hard exclusions</h3>
              <ul className={ui.list}>
                {s.exclusions.map((e) => (
                  <li key={`${e.field}-${e.op}`}>
                    {e.fired
                      ? "Applies"
                      : e.status === "unchecked"
                        ? "Not checked (no evidence)"
                        : "Does not apply"}
                    {" — "}
                    {e.field.replace(/_/g, " ")}{" "}
                    {e.op === "in" ? "is one of" : e.op === "gt" ? "over" : "under"}{" "}
                    {Array.isArray(e.value) ? e.value.join(", ") : e.value.toLocaleString("en-US")}{" "}
                    ({e.reason})
                  </li>
                ))}
              </ul>
            </div>
          )}
          {canOverride && (
            <OverrideForm
              tenantId={tenantId}
              score={s}
              onDone={() => {
                scores.reload();
                onChanged();
              }}
            />
          )}
          {history.length > 1 && (
            <details>
              <summary>Earlier scores ({history.length - 1})</summary>
              <ul className={ui.list}>
                {history.slice(1).map((h) => (
                  <li key={h.id}>
                    {formatDate(h.created_at)}: {h.score}/{h.scale} —{" "}
                    {resultLabel(h.effective_result)} (rule version {h.rule_version})
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </section>
  );
}
