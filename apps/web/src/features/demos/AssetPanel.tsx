"use client";

import { type FormEvent, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { sizeText } from "./format";
import type { Demo } from "./types";

const MAX = 25 * 1024 * 1024;

export function AssetPanel({
  demo,
  editable,
  onChanged,
  tenantId,
}: {
  demo: Demo;
  editable: boolean;
  onChanged: () => void;
  tenantId: string | null;
}) {
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const form = new FormData(formEl);
    const file = form.get("file");
    if (!(file instanceof File) || !file.name) {
      setMsg("Choose a file first.");
      return;
    }
    if (file.size > MAX) {
      setMsg("Files can be at most 25 MB.");
      return;
    }
    setBusy(true);
    const r = await apiRequest("POST", `/api/v1/demos/${demo.id}/assets`, {
      tenantId,
      body: form,
      timeoutMs: 60_000,
    });
    setBusy(false);
    setMsg(r.ok ? null : r.error.message);
    if (r.ok) {
      formEl.reset();
      onChanged();
    }
  }

  async function remove(assetId: string) {
    const r = await apiRequest("DELETE", `/api/v1/demos/${demo.id}/assets/${assetId}`, {
      tenantId,
    });
    setMsg(r.ok ? null : r.error.message);
    if (r.ok) onChanged();
  }

  return (
    <section className={ui.card} aria-labelledby="assets-h">
      <h2 id="assets-h" className={ui.h2}>
        Files
      </h2>
      <p className={ui.hint}>
        Slides (PDF), images or short videos the host can show. Visible to your team only.
      </p>
      {demo.assets.length === 0 ? (
        <p className={ui.muted}>No files yet.</p>
      ) : (
        <ul className={ui.list}>
          {demo.assets.map((a) => (
            <li key={a.id} className={ui.row}>
              <a
                className={ui.link}
                href={`/api/v1/demos/${demo.id}/assets/${a.id}/content`}
                target="_blank"
                rel="noreferrer"
              >
                {a.filename}
              </a>
              <span className={ui.hint}>
                {a.media_type} · {sizeText(a.size_bytes)}
              </span>
              <span className={ui.spacer} />
              {editable && (
                <button
                  type="button"
                  className={`${ui.button} ${ui.secondary}`}
                  onClick={() => remove(a.id)}
                >
                  Remove
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {editable && (
        <form className={ui.row} onSubmit={upload} aria-label="Add a file">
          <input
            className={ui.input}
            type="file"
            name="file"
            accept="application/pdf,image/png,image/jpeg,image/webp,video/mp4"
            aria-label="File"
          />
          <button type="submit" className={ui.button} disabled={busy}>
            {busy ? "Uploading…" : "Upload"}
          </button>
        </form>
      )}
      {msg && (
        <p className={ui.alert} role="alert">
          {msg}
        </p>
      )}
    </section>
  );
}
