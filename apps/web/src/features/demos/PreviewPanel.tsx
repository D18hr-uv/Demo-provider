"use client";

import { type FormEvent, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { stepKindLabel } from "./format";
import type { Preview } from "./types";

export function PreviewPanel({ demoId, tenantId }: { demoId: string; tenantId: string | null }) {
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    const question = event ? String(new FormData(event.currentTarget).get("question") ?? "") : "";
    const r = await apiRequest<Preview>("POST", `/api/v1/demos/${demoId}/preview`, {
      tenantId,
      body: question.trim() ? { question: question.trim() } : {},
    });
    if (!r.ok) {
      setError(r.error.message);
      return;
    }
    setError(null);
    setPreview(r.data);
  }

  return (
    <section className={ui.card} aria-labelledby="preview-h">
      <h2 id="preview-h" className={ui.h2}>
        Preview
      </h2>
      <p className={ui.hint}>
        See what guests will be told and try a question. Nothing is sent, booked or recorded.
      </p>
      <form className={ui.row} onSubmit={run}>
        <input
          className={ui.input}
          name="question"
          maxLength={500}
          placeholder="Ask what a guest might ask (optional)"
          aria-label="Preview question"
        />
        <button type="submit" className={`${ui.button} ${ui.secondary}`}>
          Preview
        </button>
      </form>
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
      {preview && (
        <div className={ui.stack} data-testid="preview">
          <p className={`${ui.badge} ${ui.badgeWarn}`}>PREVIEW — {preview.notice}</p>
          <p className={ui.quote}>{preview.disclosure}</p>
          <p className={ui.hint}>
            Host: {preview.host ? `${preview.host.name} (v${preview.host.version})` : "none chosen"}{" "}
            · Knowledge:{" "}
            {preview.knowledge.length
              ? preview.knowledge.map((k) => `${k.title} v${k.version}`).join(", ")
              : "none"}
          </p>
          <ol className={ui.steps}>
            {preview.steps.map((s, i) => (
              <li key={i}>
                <strong>{stepKindLabel(s.kind)}:</strong> {s.title}
                {s.config.text || s.config.prompt ? ` — ${s.config.text ?? s.config.prompt}` : ""}
              </li>
            ))}
          </ol>
          {preview.answer && (
            <p data-testid="preview-answer">
              <strong>Host answer:</strong> {preview.answer.text}
              {preview.answer.sources.length > 0 && (
                <span className={ui.hint}> (Source: {preview.answer.sources.join(", ")})</span>
              )}
              {preview.answer.abstained && <span className={ui.hint}> (no approved evidence)</span>}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
