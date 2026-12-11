"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { Field, SelectField } from "@/components/ui/Field";
import ui from "@/components/ui/ui.module.css";
import type { Business } from "@/features/businesses/types";
import { apiRequest, type ApiResult } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import type { SearchResult } from "./types";

export function AskPanel({ tenantId }: { tenantId: string }) {
  const businesses = useTenantData<Business[]>(tenantId, "/api/v1/businesses");
  const [result, setResult] = useState<ApiResult<SearchResult> | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const query = String(form.get("query") ?? "").trim();
    if (!query) return;
    const businessId = String(form.get("business_id") ?? "");
    setBusy(true);
    const r = await apiRequest<SearchResult>("POST", "/api/v1/knowledge/search", {
      tenantId,
      body: { query, ...(businessId ? { business_id: businessId } : {}) },
    });
    setBusy(false);
    setResult(r);
  }

  return (
    <section className={ui.card} aria-labelledby="ask-h">
      <h2 id="ask-h" className={ui.h2}>
        Ask your knowledge
      </h2>
      <p className={ui.hint}>
        Answers come only from approved, in-date documents and current prices, with sources. If the
        evidence is not good enough, it says so instead of guessing.
      </p>
      <form className={ui.form} onSubmit={onSubmit} aria-label="Ask a question">
        <div className={ui.grid2}>
          <Field label="Question" name="query" maxLength={500} />
          <SelectField
            label="Business"
            name="business_id"
            defaultValue=""
            options={[
              ["", "All businesses"],
              ...(businesses.result?.ok
                ? businesses.result.data.map((b) => [b.id, b.display_name] as const)
                : []),
            ]}
          />
        </div>
        <div>
          <button className={ui.button} disabled={busy}>
            Ask
          </button>
        </div>
      </form>
      <div role="status" aria-live="polite" data-testid="ask-result">
        {result &&
          (!result.ok ? (
            <p className={ui.alert}>{result.error.message}</p>
          ) : result.data.status === "ABSTAINED" ? (
            <p>
              <span className={`${ui.badge} ${ui.badgeWarn}`}>Not enough evidence</span> No approved
              source answers this. A person should reply, or add a document.
            </p>
          ) : (
            <div className={ui.stack}>
              <p>
                <span className={`${ui.badge} ${ui.badgeAllow}`}>Answered from sources</span>{" "}
                {result.data.answer}
              </p>
              <ol className={ui.list}>
                {result.data.evidence.map((e, i) => (
                  <li key={`${e.source_id}-${e.chunk_no}-${i}`}>
                    <div className={ui.row}>
                      <strong>[{i + 1}]</strong>
                      {e.source_id ? (
                        <Link className={ui.link} href={`/knowledge/${e.source_id}`}>
                          {e.title}
                        </Link>
                      ) : (
                        <span>{e.title}</span>
                      )}
                      <span className={ui.hint}>
                        {e.kind === "structured_fact"
                          ? "structured price (current)"
                          : `v${e.version} · part ${(e.chunk_no ?? 0) + 1}${e.page ? ` · page ${e.page}` : ""}`}
                        {` · score ${e.score.toFixed(2)}`}
                      </span>
                      {e.suspicious && (
                        <span className={`${ui.badge} ${ui.badgeDeny}`}>
                          Contains instruction-like text
                        </span>
                      )}
                    </div>
                    <blockquote className={ui.quote}>{e.text}</blockquote>
                  </li>
                ))}
              </ol>
            </div>
          ))}
      </div>
    </section>
  );
}
