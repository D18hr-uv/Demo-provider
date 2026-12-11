"use client";

import { useId, useState, type FormEvent } from "react";
import { Field } from "@/components/ui/Field";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { validateBusiness, type BusinessInput } from "@/lib/validation/business";
import type { Business } from "./types";

const TEXT_FIELDS = [
  "display_name",
  "legal_name",
  "industry",
  "country",
  "timezone",
  "language",
  "website",
  "description",
  "sales_objective",
  "sender_name",
  "sender_email",
] as const;
const OPTIONAL = new Set([
  "legal_name",
  "website",
  "description",
  "sales_objective",
  "sender_name",
  "sender_email",
]);

type Props = {
  tenantId: string;
  business?: Business;
  readOnly?: boolean;
  onSaved: (business: Business) => void;
};

export function BusinessForm({ tenantId, business, readOnly, onSaved }: Props) {
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const statusId = `f-status-${useId()}`;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const input: BusinessInput = {};
    for (const f of TEXT_FIELDS) input[f] = String(form.get(f) ?? "").trim();
    const clientErrors = validateBusiness(input);
    setErrors(clientErrors);
    if (Object.keys(clientErrors).length > 0) {
      setMessage("Please fix the highlighted fields.");
      return;
    }
    const body: Record<string, string | null> = { status: String(form.get("status")) };
    for (const f of TEXT_FIELDS) {
      const value = input[f] ?? "";
      if (value) body[f] = value;
      else if (business && OPTIONAL.has(f)) body[f] = null;
    }
    setBusy(true);
    const r = business
      ? await apiRequest<Business>("PATCH", `/api/v1/businesses/${business.id}`, { body, tenantId })
      : await apiRequest<Business>("POST", "/api/v1/businesses", { body, tenantId });
    setBusy(false);
    if (!r.ok) {
      setErrors(r.error.fields);
      setMessage(r.error.message);
      return;
    }
    setMessage(null);
    onSaved(r.data);
  }

  const d = (k: keyof Business) => (business?.[k] as string | null | undefined) ?? undefined;
  return (
    <form className={`${ui.card} ${ui.form}`} onSubmit={onSubmit} noValidate>
      {message && (
        <p className={ui.alert} role="alert">
          {message}
        </p>
      )}
      <fieldset disabled={readOnly || busy} style={{ border: 0, padding: 0, margin: 0 }}>
        <div className={ui.form}>
          <div className={ui.grid2}>
            <Field
              label="Company name"
              name="display_name"
              required
              defaultValue={d("display_name")}
              error={errors.display_name}
            />
            <Field
              label="Industry / category"
              name="industry"
              required
              defaultValue={d("industry")}
              error={errors.industry}
            />
            <Field
              label="Country"
              name="country"
              required
              maxLength={2}
              defaultValue={d("country") ?? "IN"}
              hint="Two-letter code, e.g. IN"
              error={errors.country}
            />
            <Field
              label="Timezone"
              name="timezone"
              required
              defaultValue={d("timezone") ?? "Asia/Kolkata"}
              hint="IANA timezone, e.g. Asia/Kolkata"
              error={errors.timezone}
            />
            <Field
              label="Language"
              name="language"
              defaultValue={d("language") ?? "en"}
              error={errors.language}
            />
            <Field
              label="Website"
              name="website"
              type="url"
              defaultValue={d("website")}
              error={errors.website}
            />
            <Field
              label="Legal entity name"
              name="legal_name"
              defaultValue={d("legal_name")}
              error={errors.legal_name}
            />
            <div className={ui.field}>
              <label htmlFor={statusId} className={ui.label}>
                Status
              </label>
              <select
                id={statusId}
                name="status"
                className={ui.input}
                defaultValue={d("status") ?? "draft"}
              >
                <option value="draft">Draft</option>
                <option value="active">Active</option>
              </select>
            </div>
            <Field
              label="Sender name"
              name="sender_name"
              defaultValue={d("sender_name")}
              error={errors.sender_name}
            />
            <Field
              label="Sender email"
              name="sender_email"
              type="email"
              defaultValue={d("sender_email")}
              error={errors.sender_email}
            />
          </div>
          <Field
            label="Description"
            name="description"
            multiline
            maxLength={2000}
            defaultValue={d("description")}
            error={errors.description}
          />
          <Field
            label="Sales objective"
            name="sales_objective"
            multiline
            maxLength={500}
            defaultValue={d("sales_objective")}
            error={errors.sales_objective}
          />
          {!readOnly && (
            <div>
              <button className={ui.button} type="submit" disabled={busy}>
                {busy ? "Saving…" : business ? "Save changes" : "Save business"}
              </button>
            </div>
          )}
        </div>
      </fieldset>
    </form>
  );
}
