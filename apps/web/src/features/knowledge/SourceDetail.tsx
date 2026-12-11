"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useId, useState, type FormEvent } from "react";
import ui from "@/components/ui/ui.module.css";
import { canManage, useSession } from "@/features/session/SessionProvider";
import { apiRequest } from "@/lib/api/client";
import { usePolling } from "@/lib/api/usePolling";
import { useTenantData } from "@/lib/api/useTenantData";
import { validateUpload } from "@/lib/validation/upload";
import { ERROR_LABEL, STATUS_LABEL, type ChunkPreview, type Source } from "./types";

const STAGES = ["extract", "chunk", "embed", "index"] as const;
const STEP_LABELS = ["Uploaded", "Text extracted", "Split into parts", "Indexed", "Approved"];

function steps(s: Source): ("done" | "current" | "failed" | "todo")[] {
  const job = s.job;
  const out: ("done" | "current" | "failed" | "todo")[] = ["done", "todo", "todo", "todo", "todo"];
  if (!job) return out;
  if (job.status === "SUCCEEDED") {
    out[1] = out[2] = out[3] = "done";
  } else if (job.stage) {
    // extract → step 1, chunk → step 2, embed/index → step 3
    const step = Math.min(3, STAGES.indexOf(job.stage) + 1 - (job.stage === "index" ? 1 : 0));
    for (let i = 1; i < step; i++) out[i] = "done";
    out[step] = job.status === "FAILED" ? "failed" : "current";
  }
  if (s.approved_version === s.version && s.status === "active") out[4] = "done";
  else if (s.status === "ready") out[4] = "current";
  return out;
}

export function SourceDetail() {
  const { id } = useParams<{ id: string }>();
  const { activeTenantId, activeMembership } = useSession();
  const source = useTenantData<Source>(activeTenantId, `/api/v1/knowledge/sources/${id}`);
  const chunks = useTenantData<ChunkPreview[]>(
    activeTenantId,
    `/api/v1/knowledge/sources/${id}/chunks`,
  );
  const [message, setMessage] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState(false);
  const fileId = `version-file-${useId()}`;
  const reload = () => {
    source.reload();
    chunks.reload();
  };
  const processing = !!source.result?.ok && source.result.data.status === "processing";
  usePolling(processing, reload);

  if (!activeTenantId || source.result === null) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  }
  if (!source.result.ok) {
    return (
      <main className={ui.page}>
        <p className={ui.alert} role="alert">
          {source.result.status === 404
            ? "This document was not found in the current workspace."
            : source.result.error.message}
        </p>
        <Link href="/knowledge">Back to knowledge</Link>
      </main>
    );
  }
  const s = source.result.data;
  const manage = canManage(activeMembership?.role) && s.status !== "deleted";

  async function act(path: string, method: "POST" | "DELETE" = "POST", body?: FormData) {
    setBusy(true);
    const r = await apiRequest<Source>(method, `/api/v1/knowledge/sources/${s.id}${path}`, {
      tenantId: activeTenantId,
      body,
      timeoutMs: 60_000,
    });
    setBusy(false);
    setConfirmDelete(false);
    setMessage(r.ok ? null : r.error.message);
    reload();
  }

  async function onNewVersion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const form = new FormData(formEl);
    const file = form.get("file");
    const chosen = file instanceof File && file.name ? file : null;
    const err = validateUpload({
      title: s.title,
      rights_basis: s.rights_basis,
      file: chosen ? { name: chosen.name, size: chosen.size } : null,
    }).file;
    if (err) {
      setMessage(err);
      return;
    }
    await act("/versions", "POST", form);
    formEl.reset();
  }

  const progress = steps(s);
  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div className={ui.row}>
        <h1 className={ui.h1}>{s.title}</h1>
        <span className={ui.badge} data-testid="source-status">
          {STATUS_LABEL[s.status]}
        </span>
        <span className={ui.hint}>
          version {s.version}
          {s.approved_version ? ` · approved v${s.approved_version}` : ""}
        </span>
      </div>
      {message && (
        <p className={ui.alert} role="alert">
          {message}
        </p>
      )}
      {s.status === "failed" && s.error_code && (
        <p className={ui.alert} role="alert">
          {ERROR_LABEL[s.error_code] ?? s.error_code}
        </p>
      )}
      <section className={ui.card} aria-labelledby="proc-h">
        <h2 id="proc-h" className={ui.h2}>
          Processing
        </h2>
        <ol className={ui.steps}>
          {STEP_LABELS.map((label, i) => (
            <li key={label} data-state={progress[i]}>
              {label}
            </li>
          ))}
        </ol>
        <dl className={ui.meta}>
          <dt>File</dt>
          <dd>
            {s.original_filename} ({s.file_type.toUpperCase()}, {(s.size_bytes / 1024).toFixed(1)}{" "}
            KB)
          </dd>
          <dt>Rights</dt>
          <dd>{s.rights_basis.replace("_", " ")}</dd>
          <dt>Malware check</dt>
          <dd>
            {s.scan_mode === "SIMULATED"
              ? "Simulated locally (test signature only, not a real scanner)"
              : s.scan_mode}
          </dd>
          <dt>Parts</dt>
          <dd>{s.chunk_count}</dd>
          <dt>Expires</dt>
          <dd>{s.expires_at ? new Date(s.expires_at).toLocaleDateString() : "Never"}</dd>
          <dt>Checksum</dt>
          <dd>
            <code>{s.checksum.slice(0, 16)}…</code>
          </dd>
        </dl>
        {manage && (
          <div className={ui.row}>
            {s.status === "ready" && (
              <button className={ui.button} disabled={busy} onClick={() => act("/approve")}>
                Approve for agents
              </button>
            )}
            <button
              className={`${ui.button} ${ui.secondary}`}
              disabled={busy || processing}
              onClick={() => act("/reprocess")}
            >
              Reprocess
            </button>
            <span className={ui.spacer} />
            {confirmDelete ? (
              <>
                <span className={ui.hint}>
                  Delete this document and everything derived from it?
                </span>
                <button className={ui.button} disabled={busy} onClick={() => act("", "DELETE")}>
                  Confirm delete
                </button>
                <button
                  className={`${ui.button} ${ui.secondary}`}
                  onClick={() => setConfirmDelete(false)}
                >
                  Cancel
                </button>
              </>
            ) : (
              <button
                className={`${ui.button} ${ui.secondary}`}
                onClick={() => setConfirmDelete(true)}
              >
                Delete
              </button>
            )}
          </div>
        )}
      </section>
      {manage && (
        <form
          className={`${ui.card} ${ui.form}`}
          onSubmit={onNewVersion}
          aria-label="Upload new version"
        >
          <h2 className={ui.h2}>Upload a new version</h2>
          <p className={ui.hint}>
            The approved version keeps answering until the new one is processed. After that the old
            text is removed and the new version needs approval.
          </p>
          <label htmlFor={fileId} className={ui.label}>
            Replacement file
          </label>
          <input id={fileId} name="file" type="file" accept=".pdf,.docx,.txt,.md,.markdown" />
          <div>
            <button className={ui.button} disabled={busy}>
              Upload new version
            </button>
          </div>
        </form>
      )}
      <section className={ui.card} aria-labelledby="chunks-h">
        <h2 id="chunks-h" className={ui.h2}>
          Parts preview
        </h2>
        {chunks.result?.ok && chunks.result.data.length > 0 ? (
          <ol className={ui.list}>
            {chunks.result.data.map((c) => (
              <li key={`${c.source_version}-${c.chunk_no}`}>
                <div className={ui.row}>
                  <strong>Part {c.chunk_no + 1}</strong>
                  <span className={ui.hint}>
                    v{c.source_version}
                    {c.page ? ` · page ${c.page}` : ""}
                  </span>
                  {c.suspicious && (
                    <span className={`${ui.badge} ${ui.badgeDeny}`}>
                      Contains instruction-like text — treated as data only
                    </span>
                  )}
                </div>
                <blockquote className={ui.quote}>{c.text}</blockquote>
              </li>
            ))}
          </ol>
        ) : (
          <p className={ui.muted}>No parts.</p>
        )}
      </section>
    </main>
  );
}
