"use client";

import { useState, type FormEvent } from "react";
import { Field } from "@/components/ui/Field";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { useSession } from "@/features/session/SessionProvider";

type Tenant = { id: string; name: string };

export function CreateTenantForm() {
  const { refresh, setActiveTenant } = useSession();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const form = new FormData(formEl);
    setBusy(true);
    const r = await apiRequest<Tenant>("POST", "/api/v1/tenants", {
      body: {
        name: String(form.get("name") ?? ""),
        default_timezone: String(form.get("default_timezone") ?? "Asia/Kolkata"),
      },
    });
    setBusy(false);
    if (!r.ok) {
      setErrors(r.error.fields);
      setMessage(r.error.message);
      return;
    }
    setErrors({});
    setMessage(null);
    formEl.reset();
    setActiveTenant(r.data.id);
    await refresh();
  }

  return (
    <form className={`${ui.card} ${ui.form}`} onSubmit={onSubmit} noValidate>
      <h2 className={ui.label}>Create a workspace (tenant)</h2>
      {message && (
        <p className={ui.alert} role="alert">
          {message}
        </p>
      )}
      <div className={ui.grid2}>
        <Field label="Workspace name" name="name" required error={errors.name} />
        <Field
          label="Default timezone"
          name="default_timezone"
          defaultValue="Asia/Kolkata"
          error={errors.default_timezone}
          hint="IANA timezone, e.g. Asia/Kolkata"
        />
      </div>
      <div>
        <button className={ui.button} type="submit" disabled={busy}>
          {busy ? "Creating…" : "Create workspace"}
        </button>
      </div>
    </form>
  );
}
