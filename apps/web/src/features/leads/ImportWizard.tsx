"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useId, useState, type FormEvent } from "react";
import { SelectField } from "@/components/ui/Field";
import ui from "@/components/ui/ui.module.css";
import type { Business } from "@/features/businesses/types";
import { useSession } from "@/features/session/SessionProvider";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { cleanMapping, describeMatch, importAction, mappingProblems, pageLabel } from "./import";
import {
  FIELDS,
  OUTCOME_LABEL,
  canImport,
  type ImportRow,
  type LeadImport,
  type Summary,
} from "./types";

const MAX_BYTES = 2 * 1024 * 1024;
const ROWS_PAGE = 200;
const STATUS_LABEL: Record<LeadImport["status"], string> = {
  uploaded: "Uploaded — choose columns",
  previewed: "Checked — ready to import",
  committed: "Imported",
  rolled_back: "Undone",
  cancelled: "Cancelled",
};

export function ImportWizard() {
  const params = useSearchParams();
  const router = useRouter();
  const { activeTenantId, activeMembership } = useSession();
  const id = params.get("id");
  if (!activeTenantId) {
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );
  }
  if (!canImport(activeMembership?.role)) {
    return (
      <main className={ui.page}>
        <p className={ui.alert} role="alert">
          Only owners, admins and sales managers can import leads.
        </p>
      </main>
    );
  }
  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div>
        <h1 className={ui.h1}>Import leads</h1>
        <p className={ui.muted}>
          <Link className={ui.link} href="/leads">
            Leads
          </Link>{" "}
          · {activeMembership?.tenant_name}
        </p>
      </div>
      {id ? (
        <ImportFlow key={id} tenantId={activeTenantId} id={id} />
      ) : (
        <>
          <UploadStep
            tenantId={activeTenantId}
            onUploaded={(imp) => router.replace(`/leads/import?id=${imp.id}`)}
          />
          <RecentImports tenantId={activeTenantId} />
        </>
      )}
    </main>
  );
}

function UploadStep({
  tenantId,
  onUploaded,
}: {
  tenantId: string;
  onUploaded: (imp: LeadImport) => void;
}) {
  const businesses = useTenantData<Business[]>(tenantId, "/api/v1/businesses");
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fileId = `csv-file-${useId()}`;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const file = form.get("file");
    if (!(file instanceof File) || !file.name) return setMessage("Choose a CSV file.");
    if (file.size > MAX_BYTES) return setMessage("The file is larger than 2 MB.");
    if (!form.get("business_id")) form.delete("business_id");
    setBusy(true);
    const r = await apiRequest<LeadImport>("POST", "/api/v1/leads/imports", {
      tenantId,
      body: form,
      timeoutMs: 60_000,
    });
    setBusy(false);
    if (!r.ok) return setMessage(r.error.message);
    onUploaded(r.data);
  }

  const options: (readonly [string, string])[] = [
    ["", "No specific business"],
    ...(businesses.result?.ok
      ? businesses.result.data.map((b) => [b.id, b.display_name] as const)
      : []),
  ];
  return (
    <form
      className={`${ui.card} ${ui.form}`}
      onSubmit={onSubmit}
      noValidate
      aria-label="Upload leads"
    >
      <h2 className={ui.h2}>1. Upload a CSV file</h2>
      <p className={ui.hint}>
        UTF-8 CSV up to 2 MB and 5,000 rows, with a header row. Nothing is saved to your CRM until
        you review the check and choose Import.
      </p>
      {message && (
        <p className={ui.alert} role="alert">
          {message}
        </p>
      )}
      <div className={ui.field}>
        <label htmlFor={fileId} className={ui.label}>
          CSV file *
        </label>
        <input id={fileId} name="file" type="file" accept=".csv,text/csv" />
      </div>
      <SelectField label="Leads are for" name="business_id" options={options} defaultValue="" />
      <div>
        <button className={ui.button} disabled={busy}>
          {busy ? "Uploading…" : "Upload and continue"}
        </button>
      </div>
    </form>
  );
}

function RecentImports({ tenantId }: { tenantId: string }) {
  const { result } = useTenantData<LeadImport[]>(tenantId, "/api/v1/leads/imports");
  if (!result?.ok || result.data.length === 0) return null;
  return (
    <section className={ui.card} aria-labelledby="recent-h">
      <h2 id="recent-h" className={ui.h2}>
        Recent imports
      </h2>
      <ul className={ui.list}>
        {result.data.map((imp) => (
          <li key={imp.id} className={ui.row}>
            <Link className={ui.link} href={`/leads/import?id=${imp.id}`}>
              {imp.filename}
            </Link>
            <span className={ui.hint}>
              {imp.row_count} rows · {new Date(imp.created_at).toLocaleString()}
            </span>
            <span className={ui.spacer} />
            <span className={ui.badge}>{STATUS_LABEL[imp.status]}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function ImportFlow({ tenantId, id }: { tenantId: string; id: string }) {
  const imp = useTenantData<LeadImport>(tenantId, `/api/v1/leads/imports/${id}`);
  const [editMapping, setEditMapping] = useState(false);
  if (imp.result === null) return <p className={ui.muted}>Loading…</p>;
  if (!imp.result.ok) {
    return (
      <p className={ui.alert} role="alert">
        {imp.result.status === 404 ? "This import was not found." : imp.result.error.message}{" "}
        <Link href="/leads/import">Start a new import</Link>
      </p>
    );
  }
  const data = imp.result.data;
  const mapping = data.status === "uploaded" || (data.status === "previewed" && editMapping);
  return (
    <>
      <section className={ui.card} aria-label="Import file">
        <div className={ui.row}>
          <strong>{data.filename}</strong>
          <span className={ui.hint}>{data.row_count} rows</span>
          <span className={ui.spacer} />
          <span className={ui.badge} data-testid="import-status">
            {STATUS_LABEL[data.status]}
          </span>
        </div>
        {data.warnings.map((w) => (
          <p key={w.code} className={ui.alert} role="status">
            {w.message}
          </p>
        ))}
      </section>
      {mapping ? (
        <MappingStep
          tenantId={tenantId}
          imp={data}
          onDone={() => {
            setEditMapping(false);
            imp.reload();
          }}
        />
      ) : data.status === "cancelled" ? (
        <p className={ui.muted}>
          This import was cancelled. <Link href="/leads/import">Start a new import</Link>
        </p>
      ) : (
        <ReviewStep
          tenantId={tenantId}
          imp={data}
          onChanged={imp.reload}
          onEditMapping={() => setEditMapping(true)}
        />
      )}
    </>
  );
}

function MappingStep({
  tenantId,
  imp,
  onDone,
}: {
  tenantId: string;
  imp: LeadImport;
  onDone: () => void;
}) {
  const initial = Object.keys(imp.mapping).length ? imp.mapping : imp.suggested_mapping;
  const [errors, setErrors] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const chosen = cleanMapping(
      Object.fromEntries(FIELDS.map(([f]) => [f, String(form.get(f) ?? "")])),
    );
    const problems = mappingProblems(chosen);
    setErrors(problems);
    if (problems.length) return;
    setBusy(true);
    const r = await apiRequest<LeadImport>("PUT", `/api/v1/leads/imports/${imp.id}/mapping`, {
      tenantId,
      body: { mapping: chosen },
      timeoutMs: 60_000,
    });
    setBusy(false);
    if (!r.ok) {
      setErrors([r.error.message]);
      return;
    }
    onDone();
  }

  const options: (readonly [string, string])[] = [
    ["", "— not in this file —"],
    ...imp.headers.map((h) => [h, h] as const),
  ];
  return (
    <form
      className={`${ui.card} ${ui.form}`}
      onSubmit={onSubmit}
      noValidate
      aria-label="Match columns"
    >
      <h2 className={ui.h2}>2. Match your columns</h2>
      <p className={ui.hint}>
        We guessed from the column names. Each lead needs a name and an email or phone.
      </p>
      {errors.map((e) => (
        <p key={e} className={ui.alert} role="alert">
          {e}
        </p>
      ))}
      <div className={ui.grid2}>
        {FIELDS.map(([field, label]) => (
          <SelectField
            key={field}
            label={label}
            name={field}
            options={options}
            defaultValue={initial[field] ?? ""}
          />
        ))}
      </div>
      <details>
        <summary>First rows of the file</summary>
        <div className={ui.tableWrap}>
          <table className={ui.table}>
            <thead>
              <tr>
                {imp.headers.map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {imp.sample_rows.slice(0, 3).map((row, i) => (
                <tr key={i}>
                  {imp.headers.map((h) => (
                    <td key={h}>{row[h]}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <div>
        <button className={ui.button} disabled={busy}>
          {busy ? "Checking…" : "Check rows"}
        </button>
      </div>
    </form>
  );
}

function SummaryCards({ summary, committed }: { summary: Summary; committed: boolean }) {
  const items: [string, number | undefined][] = committed
    ? [
        ["Created", summary.created],
        ["Skipped as duplicates", summary.skipped],
        ["Had problems", summary.invalid],
        ...(summary.rolled_back !== undefined
          ? ([
              ["Removed by undo", summary.rolled_back],
              ["Kept (already worked on)", summary.kept],
            ] as [string, number | undefined][])
          : []),
      ]
    : [
        ["Rows", summary.total],
        ["New leads", summary.new],
        ["Have problems", summary.invalid],
        ["Already in CRM", summary.duplicate_existing],
        ["Repeated in file", summary.duplicate_in_file],
        ["Possible duplicates", summary.review],
      ];
  return (
    <dl className={ui.stats} data-testid="import-summary">
      {items.map(([label, value]) => (
        <div key={label} className={ui.stat}>
          <dt>{label}</dt>
          <dd>{value ?? 0}</dd>
        </div>
      ))}
    </dl>
  );
}

function ReviewStep({
  tenantId,
  imp,
  onChanged,
  onEditMapping,
}: {
  tenantId: string;
  imp: LeadImport;
  onChanged: () => void;
  onEditMapping: () => void;
}) {
  const [outcome, setOutcome] = useState("");
  const [offset, setOffset] = useState(0);
  const rows = useTenantData<ImportRow[]>(
    tenantId,
    `/api/v1/leads/imports/${imp.id}/rows?limit=${ROWS_PAGE}&offset=${offset}${
      outcome ? `&outcome=${outcome}` : ""
    }`,
  );
  const rowTotal = outcome
    ? Number((imp.summary as Record<string, number | undefined>)[outcome] ?? 0)
    : imp.summary.total;
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmUndo, setConfirmUndo] = useState(false);
  const committed = imp.status === "committed" || imp.status === "rolled_back";
  const action = importAction(imp.summary);

  async function call(method: "POST" | "PATCH", path: string, body?: unknown) {
    setBusy(true);
    const r = await apiRequest<unknown>(method, `/api/v1/leads/imports/${imp.id}${path}`, {
      tenantId,
      body,
      timeoutMs: 120_000,
    });
    setBusy(false);
    setConfirmUndo(false);
    setMessage(r.ok ? null : r.error.message);
    rows.reload();
    onChanged();
  }

  return (
    <section className={`${ui.card} ${ui.stack}`} aria-labelledby="review-h">
      <h2 id="review-h" className={ui.h2}>
        {committed ? "Import report" : "3. Check and import"}
      </h2>
      {message && (
        <p className={ui.alert} role="alert">
          {message}
        </p>
      )}
      <SummaryCards summary={imp.summary} committed={committed} />
      {imp.status === "previewed" && (
        <div className={ui.row}>
          <button
            className={ui.button}
            disabled={busy || !!action.blocked}
            onClick={() => call("POST", "/commit")}
          >
            Import {action.creates} lead{action.creates === 1 ? "" : "s"}
          </button>
          {action.blocked && <span className={ui.hint}>{action.blocked}</span>}
          {imp.summary.review_undecided > 0 && (
            <>
              <button
                className={`${ui.button} ${ui.secondary}`}
                disabled={busy}
                onClick={() => call("POST", "/decisions", { decision: "skip" })}
              >
                Skip all undecided ({imp.summary.review_undecided})
              </button>
              <button
                className={`${ui.button} ${ui.secondary}`}
                disabled={busy}
                onClick={() => call("POST", "/decisions", { decision: "create" })}
              >
                Create all undecided
              </button>
            </>
          )}
          <span className={ui.spacer} />
          <button className={`${ui.button} ${ui.secondary}`} onClick={onEditMapping}>
            Change columns
          </button>
          <button
            className={`${ui.button} ${ui.secondary}`}
            disabled={busy}
            onClick={() => call("POST", "/cancel")}
          >
            Cancel import
          </button>
        </div>
      )}
      {committed && (
        <div className={ui.row}>
          {imp.source_id && (
            <Link className={ui.link} href={`/leads?source=${imp.source_id}`}>
              View imported leads
            </Link>
          )}
          <span className={ui.spacer} />
          {imp.status === "committed" &&
            (confirmUndo ? (
              <>
                <span className={ui.hint}>
                  Remove leads from this import that nobody has worked on yet?
                </span>
                <button
                  className={ui.button}
                  disabled={busy}
                  onClick={() => call("POST", "/rollback")}
                >
                  Confirm undo
                </button>
                <button
                  className={`${ui.button} ${ui.secondary}`}
                  onClick={() => setConfirmUndo(false)}
                >
                  Keep
                </button>
              </>
            ) : (
              <button
                className={`${ui.button} ${ui.secondary}`}
                onClick={() => setConfirmUndo(true)}
              >
                Undo this import
              </button>
            ))}
        </div>
      )}
      <div className={ui.row}>
        <label className={ui.label} htmlFor={`outcome-${imp.id}`}>
          Show
        </label>
        <select
          id={`outcome-${imp.id}`}
          className={ui.input}
          value={outcome}
          onChange={(e) => {
            setOutcome(e.target.value);
            setOffset(0);
          }}
        >
          <option value="">All rows</option>
          {(Object.keys(OUTCOME_LABEL) as ImportRow["outcome"][])
            .filter((o) => o !== "pending")
            .map((o) => (
              <option key={o} value={o}>
                {OUTCOME_LABEL[o]}
              </option>
            ))}
        </select>
      </div>
      {rows.result?.ok ? (
        <>
          <RowsTable
            rows={rows.result.data}
            editable={imp.status === "previewed" && !busy}
            onDecide={(row, decision) => call("PATCH", `/rows/${row}`, { decision })}
          />
          {rowTotal > ROWS_PAGE && (
            <div className={ui.row}>
              <span className={ui.hint}>
                {pageLabel(offset, rows.result.data.length, rowTotal)}
              </span>
              <span className={ui.spacer} />
              <button
                className={`${ui.button} ${ui.secondary}`}
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - ROWS_PAGE))}
              >
                Previous rows
              </button>
              <button
                className={`${ui.button} ${ui.secondary}`}
                disabled={offset + ROWS_PAGE >= rowTotal}
                onClick={() => setOffset(offset + ROWS_PAGE)}
              >
                Next rows
              </button>
            </div>
          )}
        </>
      ) : (
        <p className={ui.muted}>Loading rows…</p>
      )}
    </section>
  );
}

function RowsTable({
  rows,
  editable,
  onDecide,
}: {
  rows: ImportRow[];
  editable: boolean;
  onDecide: (rowNo: number, decision: "create" | "skip") => void;
}) {
  if (rows.length === 0) return <p className={ui.muted}>No rows here.</p>;
  return (
    <div className={ui.tableWrap}>
      <table className={ui.table}>
        <thead>
          <tr>
            <th>Row</th>
            <th>Name</th>
            <th>Email / phone</th>
            <th>Result</th>
            <th>Details</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.row_no} data-testid={`row-${r.row_no}`}>
              <td>{r.row_no}</td>
              <td>{r.values.full_name ?? <span className={ui.muted}>(missing)</span>}</td>
              <td>{r.values.email ?? r.values.phone ?? ""}</td>
              <td>
                <span
                  className={`${ui.badge} ${
                    r.outcome === "new"
                      ? ui.badgeAllow
                      : r.outcome === "invalid"
                        ? ui.badgeDeny
                        : r.outcome === "review"
                          ? ui.badgeWarn
                          : ""
                  }`}
                >
                  {OUTCOME_LABEL[r.outcome]}
                </span>
                {r.result === "created" && r.lead_id && (
                  <>
                    {" "}
                    <Link className={ui.link} href={`/leads/${r.lead_id}`}>
                      Created
                    </Link>
                  </>
                )}
                {r.result === "rolled_back" && <span className={ui.hint}> Removed by undo</span>}
              </td>
              <td>
                {r.errors.map((e) => (
                  <div key={e.code}>{e.message}</div>
                ))}
                {r.match && (
                  <div>
                    {describeMatch(r.match)}
                    {r.match.lead_id && (
                      <>
                        {" "}
                        <Link className={ui.link} href={`/leads/${r.match.lead_id}`}>
                          open
                        </Link>
                      </>
                    )}
                  </div>
                )}
                {r.formula_like && (
                  <div className={ui.hint}>
                    Starts like a spreadsheet formula — kept as plain text.
                  </div>
                )}
                {r.outcome === "review" && (
                  <div className={ui.row} role="group" aria-label={`Decision for row ${r.row_no}`}>
                    <button
                      className={`${ui.button} ${r.decision === "create" ? "" : ui.secondary}`}
                      aria-pressed={r.decision === "create"}
                      disabled={!editable}
                      onClick={() => onDecide(r.row_no, "create")}
                    >
                      Create new lead
                    </button>
                    <button
                      className={`${ui.button} ${r.decision === "skip" ? "" : ui.secondary}`}
                      aria-pressed={r.decision === "skip"}
                      disabled={!editable}
                      onClick={() => onDecide(r.row_no, "skip")}
                    >
                      Skip
                    </button>
                  </div>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
