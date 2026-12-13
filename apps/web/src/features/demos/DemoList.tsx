"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import type { Business } from "@/features/businesses/types";
import { useSession } from "@/features/session/SessionProvider";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { DEMO_TYPES, canManageDemos, demoTypeLabel, publishStateText } from "./format";
import type { Demo, DemoSummary } from "./types";

export function DemoList() {
  const { activeTenantId, activeMembership } = useSession();
  const router = useRouter();
  const demos = useTenantData<DemoSummary[]>(activeTenantId, "/api/v1/demos");
  const businesses = useTenantData<Business[]>(activeTenantId, "/api/v1/businesses");
  const [error, setError] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const manager = canManageDemos(activeMembership?.role);

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const r = await apiRequest<Demo>("POST", "/api/v1/demos", {
      tenantId: activeTenantId,
      body: {
        business_id: form.get("business_id"),
        name: String(form.get("name") ?? "").trim(),
        demo_type: form.get("demo_type"),
        duration_minutes: Number(form.get("duration_minutes")),
      },
    });
    if (!r.ok) {
      setError(r.error.message);
      setFields(r.error.fields);
      return;
    }
    router.push(`/demos/${r.data.id}`);
  }

  async function clone(id: string) {
    const r = await apiRequest<Demo>("POST", `/api/v1/demos/${id}/clone`, {
      tenantId: activeTenantId,
    });
    if (r.ok) router.push(`/demos/${r.data.id}`);
    else setError(r.error.message);
  }

  const bizList = businesses.result?.ok ? businesses.result.data : [];
  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div className={ui.row}>
        <h1 className={ui.h1}>Demo Studio</h1>
        <span className={ui.spacer} />
        <Link className={ui.link} href="/demo-sessions">
          Sessions
        </Link>
        <Link className={ui.link} href="/demos/availability">
          Availability
        </Link>
      </div>
      <p className={ui.hint}>
        Reusable demos hosted by an AI assistant. Publish a version, then share a booking link or
        schedule a group session. The live meeting room and AI host arrive in P9: guests currently
        wait in the lobby.
      </p>
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
      {demos.result === null ? (
        <p className={ui.muted}>Loading…</p>
      ) : !demos.result.ok ? (
        <p className={ui.alert} role="alert">
          {demos.result.error.message}
        </p>
      ) : demos.result.data.length === 0 ? (
        <p className={ui.muted}>No demos yet.</p>
      ) : (
        <ul className={ui.list} aria-label="Demos">
          {demos.result.data.map((d) => (
            <li key={d.id} className={ui.card}>
              <div className={ui.row}>
                <Link className={ui.link} href={`/demos/${d.id}`}>
                  <strong>{d.name}</strong>
                </Link>
                <span className={ui.badge}>{demoTypeLabel(d.demo_type)}</span>
                <span
                  className={d.current_version ? `${ui.badge} ${ui.badgeAllow}` : ui.badge}
                  data-testid="demo-state"
                >
                  {publishStateText(d)}
                </span>
                <span className={ui.spacer} />
                {manager && (
                  <button
                    type="button"
                    className={`${ui.button} ${ui.secondary}`}
                    onClick={() => clone(d.id)}
                  >
                    Clone
                  </button>
                )}
              </div>
              <p className={ui.hint}>
                {d.business_name} · {d.duration_minutes} minutes
              </p>
            </li>
          ))}
        </ul>
      )}
      {manager && (
        <form className={`${ui.card} ${ui.form}`} onSubmit={create} aria-label="New demo">
          <h2 className={ui.h2}>New demo</h2>
          <label className={ui.field}>
            <span className={ui.label}>Name</span>
            <input className={ui.input} name="name" required maxLength={120} />
            {fields.name && <span className={ui.fieldError}>{fields.name}</span>}
          </label>
          <label className={ui.field}>
            <span className={ui.label}>Business</span>
            <select className={ui.input} name="business_id" required>
              {bizList.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.display_name}
                </option>
              ))}
            </select>
          </label>
          <label className={ui.field}>
            <span className={ui.label}>What kind of demo</span>
            <select className={ui.input} name="demo_type" defaultValue="software">
              {DEMO_TYPES.map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className={ui.field}>
            <span className={ui.label}>Length (minutes)</span>
            <input
              className={ui.input}
              name="duration_minutes"
              type="number"
              min={10}
              max={120}
              defaultValue={30}
            />
          </label>
          <button type="submit" className={ui.button} disabled={bizList.length === 0}>
            Create demo
          </button>
        </form>
      )}
    </main>
  );
}
