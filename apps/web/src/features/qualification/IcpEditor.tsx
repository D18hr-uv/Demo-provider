"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import ui from "@/components/ui/ui.module.css";
import { useSession } from "@/features/session/SessionProvider";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { formatDate, splitList, weightTotal } from "./explain";
import { canManageIcp, type Icp, type IcpRules, type Weights } from "./types";

const DEFAULT_RULES: IcpRules = {
  weights: { company_fit: 30, need: 25, role: 15, timing: 15, commercial: 10, data_confidence: 5 },
  company_fit: { industries: [], countries: [], employee_min: null, employee_max: null },
  role: { title_keywords: [] },
  need: { keywords: [] },
  timing: { window_days: 180 },
  exclusions: [],
  qualify_threshold: 60,
};

const WEIGHT_LABEL: Record<keyof Weights, string> = {
  company_fit: "Company fit",
  need: "Stated need",
  role: "Decision-maker relevance",
  timing: "Intent / timing",
  commercial: "Budget / commercial fit",
  data_confidence: "Data confidence",
};

const EXCLUSION_FIELDS = [
  ["industry", "Industry"],
  ["country", "Country"],
  ["company_domain", "Company website"],
  ["employee_count", "Company size"],
] as const;

type ExclusionDraft = { field: string; op: "in" | "lt" | "gt"; value: string; reason: string };

function toDrafts(rules: IcpRules): ExclusionDraft[] {
  return rules.exclusions.map((e) => ({
    field: e.field,
    op: e.op,
    value: Array.isArray(e.value) ? e.value.join(", ") : String(e.value),
    reason: e.reason,
  }));
}

function numberOrNull(v: FormDataEntryValue | null): number | null {
  const s = String(v ?? "").trim();
  return s === "" ? null : Number(s);
}

function Form({
  tenantId,
  businessId,
  current,
  readOnly,
  onSaved,
}: {
  tenantId: string;
  businessId: string;
  current: Icp | null;
  readOnly: boolean;
  onSaved: (version: number) => void;
}) {
  const rules = current?.rules ?? DEFAULT_RULES;
  const [weights, setWeights] = useState<Weights>(rules.weights);
  const [exclusions, setExclusions] = useState<ExclusionDraft[]>(toDrafts(rules));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const total = weightTotal(weights);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const body = {
      name: String(f.get("name") ?? "").trim() || "Ideal customer profile",
      weights,
      company_fit: {
        industries: splitList(String(f.get("industries") ?? "")),
        countries: splitList(String(f.get("countries") ?? "")).map((c) => c.toUpperCase()),
        employee_min: numberOrNull(f.get("employee_min")),
        employee_max: numberOrNull(f.get("employee_max")),
      },
      role: { title_keywords: splitList(String(f.get("title_keywords") ?? "")) },
      need: { keywords: splitList(String(f.get("need_keywords") ?? "")) },
      timing: { window_days: Number(f.get("window_days")) },
      exclusions: exclusions.map((e) => ({
        field: e.field,
        op: e.op,
        value: e.field === "employee_count" ? Number(e.value) : splitList(e.value),
        reason: e.reason.trim(),
      })),
      qualify_threshold: Number(f.get("qualify_threshold")),
    };
    setBusy(true);
    const r = await apiRequest<Icp>("POST", `/api/v1/businesses/${businessId}/icp`, {
      tenantId,
      body,
    });
    setBusy(false);
    if (!r.ok) {
      const fields = Object.entries(r.error.fields);
      setError(
        fields.length
          ? `${r.error.message} ${fields.map(([k, v]) => `${k}: ${v}`).join("; ")}`
          : r.error.message,
      );
      return;
    }
    setError(null);
    onSaved(r.data.version);
  }

  function setExclusion(i: number, patch: Partial<ExclusionDraft>) {
    setExclusions((list) =>
      list.map((e, n) => {
        if (n !== i) return e;
        const next = { ...e, ...patch };
        if (patch.field) next.op = patch.field === "employee_count" ? "gt" : "in";
        return next;
      }),
    );
  }

  return (
    <form className={`${ui.card} ${ui.form}`} onSubmit={submit} aria-label="Ideal customer profile">
      {error && (
        <p className={ui.alert} role="alert">
          {error}
        </p>
      )}
      <fieldset disabled={readOnly || busy} className={ui.stack}>
        <div className={ui.field}>
          <label className={ui.label} htmlFor="icp-name">
            Profile name
          </label>
          <input
            id="icp-name"
            name="name"
            className={ui.input}
            defaultValue={current?.name ?? ""}
          />
        </div>
        <h2 className={ui.h2}>Weights</h2>
        <p className={ui.hint} role="status" aria-live="polite">
          Total {total} of 100{total !== 100 ? " — weights must add up to 100" : ""}. Set a weight
          to 0 to leave a criterion out.
        </p>
        <div className={ui.grid2}>
          {(Object.keys(WEIGHT_LABEL) as (keyof Weights)[]).map((k) => (
            <div key={k} className={ui.field}>
              <label className={ui.label} htmlFor={`w-${k}`}>
                {WEIGHT_LABEL[k]}
              </label>
              <input
                id={`w-${k}`}
                type="number"
                min={0}
                max={100}
                className={ui.input}
                value={weights[k]}
                onChange={(e) => setWeights({ ...weights, [k]: Number(e.target.value) })}
              />
            </div>
          ))}
        </div>
        <h2 className={ui.h2}>Criteria</h2>
        <p className={ui.hint}>Separate values with commas. Matching ignores case.</p>
        <div className={ui.grid2}>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="icp-industries">
              Target industries
            </label>
            <input
              id="icp-industries"
              name="industries"
              className={ui.input}
              defaultValue={rules.company_fit.industries.join(", ")}
            />
          </div>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="icp-countries">
              Target countries (2-letter codes)
            </label>
            <input
              id="icp-countries"
              name="countries"
              className={ui.input}
              defaultValue={rules.company_fit.countries.join(", ")}
            />
          </div>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="icp-emp-min">
              Smallest company (employees)
            </label>
            <input
              id="icp-emp-min"
              name="employee_min"
              type="number"
              min={0}
              className={ui.input}
              defaultValue={rules.company_fit.employee_min ?? ""}
            />
          </div>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="icp-emp-max">
              Largest company (employees)
            </label>
            <input
              id="icp-emp-max"
              name="employee_max"
              type="number"
              min={0}
              className={ui.input}
              defaultValue={rules.company_fit.employee_max ?? ""}
            />
          </div>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="icp-roles">
              Decision-maker job titles
            </label>
            <input
              id="icp-roles"
              name="title_keywords"
              className={ui.input}
              defaultValue={rules.role.title_keywords.join(", ")}
            />
          </div>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="icp-need">
              Need keywords
            </label>
            <input
              id="icp-need"
              name="need_keywords"
              className={ui.input}
              defaultValue={rules.need.keywords.join(", ")}
            />
          </div>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="icp-window">
              Timing signals count for (days)
            </label>
            <input
              id="icp-window"
              name="window_days"
              type="number"
              min={1}
              max={730}
              className={ui.input}
              defaultValue={rules.timing.window_days}
            />
          </div>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="icp-threshold">
              Qualify at score
            </label>
            <input
              id="icp-threshold"
              name="qualify_threshold"
              type="number"
              min={1}
              max={100}
              className={ui.input}
              defaultValue={rules.qualify_threshold}
            />
          </div>
        </div>
        <h2 className={ui.h2}>Hard exclusions</h2>
        <p className={ui.hint}>
          A lead is excluded only when evidence shows the condition. Names, contact details and
          personal characteristics can never be used.
        </p>
        {exclusions.map((e, i) => (
          <div key={i} className={ui.row} data-testid="exclusion">
            <select
              aria-label="Exclusion field"
              className={ui.input}
              value={e.field}
              onChange={(ev) => setExclusion(i, { field: ev.target.value })}
            >
              {EXCLUSION_FIELDS.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
            {e.field === "employee_count" ? (
              <select
                aria-label="Exclusion comparison"
                className={ui.input}
                value={e.op}
                onChange={(ev) => setExclusion(i, { op: ev.target.value as "lt" | "gt" })}
              >
                <option value="gt">over</option>
                <option value="lt">under</option>
              </select>
            ) : (
              <span>is one of</span>
            )}
            <input
              aria-label="Exclusion values"
              className={ui.input}
              value={e.value}
              onChange={(ev) => setExclusion(i, { value: ev.target.value })}
            />
            <input
              aria-label="Exclusion reason"
              className={ui.input}
              placeholder="Reason"
              value={e.reason}
              onChange={(ev) => setExclusion(i, { reason: ev.target.value })}
            />
            <button
              type="button"
              className={`${ui.button} ${ui.secondary}`}
              onClick={() => setExclusions((l) => l.filter((_, n) => n !== i))}
            >
              Remove
            </button>
          </div>
        ))}
        <div>
          <button
            type="button"
            className={`${ui.button} ${ui.secondary}`}
            onClick={() =>
              setExclusions((l) => [...l, { field: "industry", op: "in", value: "", reason: "" }])
            }
          >
            Add exclusion
          </button>
        </div>
        {!readOnly && (
          <div>
            <button className={ui.button} disabled={total !== 100}>
              Save new version
            </button>
          </div>
        )}
      </fieldset>
    </form>
  );
}

export function IcpEditor() {
  const { id } = useParams<{ id: string }>();
  const { activeTenantId, activeMembership } = useSession();
  const icp = useTenantData<Icp | null>(activeTenantId, `/api/v1/businesses/${id}/icp`);
  const versions = useTenantData<Icp[]>(activeTenantId, `/api/v1/businesses/${id}/icp/versions`);
  // Kept here, not in the form: the form remounts for the new version after a save.
  const [savedVersion, setSavedVersion] = useState<number | null>(null);

  if (!activeTenantId || icp.result === null) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  }
  if (!icp.result.ok) {
    return (
      <main className={ui.page}>
        <p className={ui.alert} role="alert">
          {icp.result.status === 404
            ? "This business was not found in the current workspace."
            : icp.result.error.message}
        </p>
        <Link href="/business">Back to businesses</Link>
      </main>
    );
  }
  const current = icp.result.data;
  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div className={ui.row}>
        <h1 className={ui.h1}>Ideal customer profile</h1>
        {current && <span className={ui.badge}>Version {current.version} active</span>}
        <span className={ui.spacer} />
        <Link className={ui.link} href={`/business/${id}`}>
          Back to business
        </Link>
      </div>
      <p className={ui.muted}>
        Leads are scored against the active version. Saving creates a new version; earlier scores
        keep the version they used.
      </p>
      <Form
        key={current?.id ?? "new"}
        tenantId={activeTenantId}
        businessId={id}
        current={current}
        readOnly={!canManageIcp(activeMembership?.role)}
        onSaved={(version) => {
          setSavedVersion(version);
          icp.reload();
          versions.reload();
        }}
      />
      {savedVersion !== null && current?.version === savedVersion && (
        <p className={ui.muted} role="status">
          Saved as version {savedVersion}.
        </p>
      )}
      {versions.result?.ok && versions.result.data.length > 0 && (
        <section className={ui.card} aria-labelledby="icp-versions-h">
          <h2 id="icp-versions-h" className={ui.h2}>
            Versions
          </h2>
          <ul className={ui.list}>
            {versions.result.data.map((v) => (
              <li key={v.id}>
                Version {v.version} · {v.status} · saved {formatDate(v.created_at)} · threshold{" "}
                {v.rules.qualify_threshold}
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
