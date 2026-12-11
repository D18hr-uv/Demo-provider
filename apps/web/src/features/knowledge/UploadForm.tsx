"use client";

import { useId, useState, type FormEvent } from "react";
import { Field, SelectField } from "@/components/ui/Field";
import ui from "@/components/ui/ui.module.css";
import type { Business } from "@/features/businesses/types";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { validateUpload } from "@/lib/validation/upload";
import { RIGHTS, type Source } from "./types";

export function UploadForm({ tenantId, onUploaded }: { tenantId: string; onUploaded: () => void }) {
  const businesses = useTenantData<Business[]>(tenantId, "/api/v1/businesses");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fileId = `upload-file-${useId()}`;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const form = new FormData(formEl);
    const file = form.get("file");
    const chosen = file instanceof File && file.name ? file : null;
    const clientErrors = validateUpload({
      title: String(form.get("title") ?? ""),
      rights_basis: String(form.get("rights_basis") ?? ""),
      file: chosen ? { name: chosen.name, size: chosen.size } : null,
    });
    setErrors(clientErrors);
    if (Object.keys(clientErrors).length > 0) {
      setMessage(null);
      return;
    }
    for (const key of ["business_id", "expires_at"]) {
      if (!form.get(key)) form.delete(key);
    }
    setBusy(true);
    const r = await apiRequest<Source>("POST", "/api/v1/knowledge/sources", {
      tenantId,
      body: form,
      timeoutMs: 60_000,
    });
    setBusy(false);
    if (!r.ok) {
      setErrors(r.error.fields);
      setMessage(r.error.message);
      return;
    }
    setMessage(null);
    formEl.reset();
    onUploaded();
  }

  const businessOptions: (readonly [string, string])[] = [
    ["", "Whole workspace"],
    ...(businesses.result?.ok
      ? businesses.result.data.map((b) => [b.id, b.display_name] as const)
      : []),
  ];

  return (
    <form
      className={`${ui.card} ${ui.form}`}
      onSubmit={onSubmit}
      noValidate
      aria-label="Upload a document"
    >
      <h2 className={ui.h2}>Upload a document</h2>
      <p className={ui.hint}>
        PDF, Word (.docx), text or Markdown, up to 10 MB. New documents are processed, then wait for
        your approval before agents can use them.
      </p>
      {message && (
        <p className={ui.alert} role="alert">
          {message}
        </p>
      )}
      <div className={ui.field}>
        <label htmlFor={fileId} className={ui.label}>
          File *
        </label>
        <input
          id={fileId}
          name="file"
          type="file"
          accept=".pdf,.docx,.txt,.md,.markdown"
          aria-invalid={errors.file ? true : undefined}
          aria-describedby={errors.file ? `${fileId}-error` : undefined}
        />
        {errors.file && (
          <span id={`${fileId}-error`} className={ui.fieldError} role="alert">
            {errors.file}
          </span>
        )}
      </div>
      <div className={ui.grid2}>
        <Field label="Title" name="title" required error={errors.title} maxLength={200} />
        <SelectField label="Rights to use" name="rights_basis" options={RIGHTS} defaultValue="" />
        <SelectField
          label="Belongs to"
          name="business_id"
          options={businessOptions}
          defaultValue=""
        />
        <Field
          label="Expires on"
          name="expires_at"
          type="date"
          hint="Optional. After this date the document is no longer used."
        />
      </div>
      {errors.rights_basis && (
        <p className={ui.fieldError} role="alert">
          {errors.rights_basis}
        </p>
      )}
      <div>
        <button className={ui.button} disabled={busy}>
          {busy ? "Uploading…" : "Upload"}
        </button>
      </div>
    </form>
  );
}
