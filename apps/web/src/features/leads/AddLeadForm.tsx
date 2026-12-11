"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { Field } from "@/components/ui/Field";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import type { Lead } from "./types";

const KEYS = [
  "full_name",
  "email",
  "phone",
  "title",
  "company_name",
  "company_domain",
  "country",
] as const;

export function AddLeadForm({ tenantId, onCreated }: { tenantId: string; onCreated: () => void }) {
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [existing, setExisting] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body: Record<string, string> = {};
    for (const k of KEYS) {
      const v = String(form.get(k) ?? "").trim();
      if (v) body[k] = k === "country" ? v.toUpperCase() : v;
    }
    const local: Record<string, string> = {};
    if (!body.full_name) local.full_name = "Enter the person's name.";
    if (!body.email && !body.phone) local.email = "Give an email address or a phone number.";
    setErrors(local);
    setExisting(null);
    if (Object.keys(local).length) return setMessage(null);
    setBusy(true);
    const r = await apiRequest<Lead>("POST", "/api/v1/leads", { tenantId, body });
    setBusy(false);
    if (!r.ok) {
      setErrors(r.error.fields);
      setMessage(r.error.message);
      if (r.error.code === "DUPLICATE_CONTACT") {
        const raw = await apiRequest<Lead[]>(
          "GET",
          `/api/v1/leads?limit=1&q=${encodeURIComponent(body.email ?? body.phone ?? "")}`,
          { tenantId },
        );
        setExisting(raw.ok && raw.data[0] ? raw.data[0].id : null);
      }
      return;
    }
    setMessage(null);
    onCreated();
  }

  return (
    <form
      className={`${ui.card} ${ui.form}`}
      onSubmit={onSubmit}
      noValidate
      aria-label="Add a lead"
    >
      <h2 className={ui.h2}>Add a lead</h2>
      {message && (
        <p className={ui.alert} role="alert">
          {message}{" "}
          {existing && (
            <Link className={ui.link} href={`/leads/${existing}`}>
              Open the existing lead
            </Link>
          )}
        </p>
      )}
      <div className={ui.grid2}>
        <Field label="Name" name="full_name" required error={errors.full_name} maxLength={300} />
        <Field label="Email" name="email" type="email" error={errors.email} maxLength={300} />
        <Field label="Phone" name="phone" error={errors.phone} hint="e.g. +91 98765 43210" />
        <Field label="Job title" name="title" maxLength={300} />
        <Field label="Company" name="company_name" maxLength={300} />
        <Field label="Company website" name="company_domain" error={errors.company_domain} />
        <Field label="Country code" name="country" error={errors.country} maxLength={2} />
      </div>
      <div>
        <button className={ui.button} disabled={busy}>
          {busy ? "Saving…" : "Save lead"}
        </button>
      </div>
    </form>
  );
}
