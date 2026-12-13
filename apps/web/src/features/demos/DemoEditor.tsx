"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import ui from "@/components/ui/ui.module.css";
import type { Agent } from "@/features/agents/types";
import type { Source } from "@/features/knowledge/types";
import { useSession } from "@/features/session/SessionProvider";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { AssetPanel } from "./AssetPanel";
import { FlowBuilder } from "./FlowBuilder";
import {
  DEMO_TYPES,
  canManageDemos,
  publishStateText,
  type SaveState,
  saveStatusText,
} from "./format";
import { LinksPanel } from "./LinksPanel";
import { PreviewPanel } from "./PreviewPanel";
import { createAutosave, draftEditor, isNewer } from "./autosave";
import type { Demo } from "./types";

type Draft = Pick<
  Demo,
  | "name"
  | "demo_type"
  | "duration_minutes"
  | "objective"
  | "audience"
  | "description"
  | "host_agent_id"
  | "disclosure_text"
  | "knowledge_source_ids"
  | "tools"
  | "access"
  | "policies"
  | "fallback"
>;

function draftOf(d: Demo): Draft {
  const {
    name,
    demo_type,
    duration_minutes,
    objective,
    audience,
    description,
    host_agent_id,
    disclosure_text,
    knowledge_source_ids,
    tools,
    access,
    policies,
    fallback,
  } = d;
  return {
    name,
    demo_type,
    duration_minutes,
    objective,
    audience,
    description,
    host_agent_id,
    disclosure_text,
    knowledge_source_ids,
    tools,
    access,
    policies,
    fallback,
  };
}

export function DemoEditor() {
  const { id } = useParams<{ id: string }>();
  const { activeTenantId, activeMembership } = useSession();
  const editable = canManageDemos(activeMembership?.role);
  const [demo, setDemo] = useState<Demo | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const saver = useRef<ReturnType<typeof createAutosave<Draft>> | null>(null);
  const [editor] = useState(() => draftEditor<Draft>());
  const [dirty, setDirty] = useState(false);
  const [save, setSave] = useState<SaveState>("idle");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [publishMsg, setPublishMsg] = useState<string | null>(null);
  const agents = useTenantData<Agent[]>(activeTenantId, "/api/v1/agents");
  const sources = useTenantData<Source[]>(activeTenantId, "/api/v1/knowledge/sources");
  const revision = useRef(0);

  const receive = useCallback(
    (r: Awaited<ReturnType<typeof apiRequest<Demo>>>) => {
      if (!r.ok) {
        setLoadError(r.error.message);
        return;
      }
      if (!isNewer(revision.current, r.data.revision)) return;
      revision.current = r.data.revision;
      setDemo(r.data);
      const loaded = draftOf(r.data);
      editor.reset(loaded);
      setDraft(loaded);
      setDirty(false);
    },
    [editor],
  );

  const load = useCallback(() => {
    apiRequest<Demo>("GET", `/api/v1/demos/${id}`, { tenantId: activeTenantId }).then(receive);
  }, [id, activeTenantId, receive]);

  useEffect(() => {
    if (!activeTenantId) return;
    let live = true;
    apiRequest<Demo>("GET", `/api/v1/demos/${id}`, { tenantId: activeTenantId }).then((r) => {
      if (live) receive(r);
    });
    return () => {
      live = false;
    };
  }, [activeTenantId, id, receive]);

  const applied = useCallback((d: Demo) => {
    if (!isNewer(revision.current, d.revision)) return;
    revision.current = d.revision;
    setDemo(d);
  }, []);

  const target = useRef({ id, tenantId: activeTenantId });
  useEffect(() => {
    target.current = { id, tenantId: activeTenantId };
  }, [id, activeTenantId]);

  useEffect(() => {
    const s = createAutosave<Draft>(
      async (value) => {
        const r = await apiRequest<Demo>("PATCH", `/api/v1/demos/${target.current.id}`, {
          tenantId: target.current.tenantId,
          body: { revision: revision.current, ...value },
        });
        if (!r.ok) {
          setSaveError(
            r.error.code === "STALE_REVISION"
              ? "someone else saved a newer version. Reload the page."
              : r.error.message,
          );
          return false;
        }
        setSaveError(null);
        applied(r.data);
        return true;
      },
      800,
      (state) => {
        setSave(state);
        setDirty(s.pending());
      },
    );
    saver.current = s;
    return () => {
      s.cancel();
    };
  }, [applied]);

  function set<K extends keyof Draft>(key: K, value: Draft[K]) {
    if (!editable) return;
    const next = editor.set(key, value);
    if (!next) return;
    setDraft(next);
    setDirty(true);
    saver.current?.change(next);
  }

  async function publish() {
    const r = await apiRequest<Demo>("POST", `/api/v1/demos/${id}/publish`, {
      tenantId: activeTenantId,
    });
    if (!r.ok) {
      setPublishMsg(r.error.message);
      return;
    }
    applied(r.data);
    setPublishMsg(`Published version ${r.data.current_version}. That version will not change.`);
  }

  if (loadError)
    return (
      <main className={ui.page}>
        <p className={ui.alert} role="alert">
          {loadError}
        </p>
      </main>
    );
  if (!demo || !draft)
    return (
      <main className={ui.page}>
        <p className={ui.muted}>Loading…</p>
      </main>
    );

  const agentList = agents.result?.ok ? agents.result.data : [];
  const approved = (sources.result?.ok ? sources.result.data : []).filter(
    (s) => s.status === "active" && s.approved_version !== null,
  );
  const disabled = !editable;

  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <div className={ui.row}>
        <Link className={ui.link} href="/demos">
          Demo Studio
        </Link>
        <span className={ui.spacer} />
        <span className={ui.badge} data-testid="publish-state">
          {publishStateText(demo)}
        </span>
        {editable && (
          <span className={ui.hint} role="status" data-testid="save-status">
            {saveStatusText(dirty && save !== "saving" ? "idle" : save, demo.revision, saveError)}
          </span>
        )}
      </div>
      <h1 className={ui.h1}>{draft.name || "Untitled demo"}</h1>
      {!editable && <p className={ui.hint}>You can view this demo. Managers can change it.</p>}

      <section className={`${ui.card} ${ui.form}`} aria-labelledby="basics-h">
        <h2 id="basics-h" className={ui.h2}>
          About the demo
        </h2>
        <label className={ui.field}>
          <span className={ui.label}>Name</span>
          <input
            className={ui.input}
            value={draft.name}
            disabled={disabled}
            maxLength={120}
            onChange={(e) => set("name", e.target.value)}
          />
        </label>
        <label className={ui.field}>
          <span className={ui.label}>Kind</span>
          <select
            className={ui.input}
            value={draft.demo_type}
            disabled={disabled}
            onChange={(e) => set("demo_type", e.target.value as Draft["demo_type"])}
          >
            {DEMO_TYPES.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <label className={ui.field}>
          <span className={ui.label}>Objective</span>
          <span className={ui.hint}>What a guest should understand by the end.</span>
          <textarea
            className={ui.input}
            value={draft.objective}
            disabled={disabled}
            maxLength={2000}
            onChange={(e) => set("objective", e.target.value)}
          />
        </label>
        <label className={ui.field}>
          <span className={ui.label}>Audience</span>
          <input
            className={ui.input}
            value={draft.audience}
            disabled={disabled}
            maxLength={200}
            onChange={(e) => set("audience", e.target.value)}
          />
        </label>
        <label className={ui.field}>
          <span className={ui.label}>Description shown on the booking page</span>
          <textarea
            className={ui.input}
            value={draft.description}
            disabled={disabled}
            maxLength={2000}
            onChange={(e) => set("description", e.target.value)}
          />
        </label>
        <label className={ui.field}>
          <span className={ui.label}>Length (minutes)</span>
          <input
            className={ui.input}
            type="number"
            min={10}
            max={120}
            value={draft.duration_minutes}
            disabled={disabled}
            onChange={(e) => set("duration_minutes", Number(e.target.value))}
          />
        </label>
      </section>

      <section className={`${ui.card} ${ui.form}`} aria-labelledby="host-h">
        <h2 id="host-h" className={ui.h2}>
          AI host and knowledge
        </h2>
        <label className={ui.field}>
          <span className={ui.label}>Host agent</span>
          <select
            className={ui.input}
            value={draft.host_agent_id ?? ""}
            disabled={disabled}
            onChange={(e) => set("host_agent_id", e.target.value || null)}
          >
            <option value="">Choose an agent</option>
            {agentList.map((a) => (
              <option key={a.id} value={a.id}>
                {a.status === "active" ? a.name : `${a.name} (${a.status})`}
              </option>
            ))}
          </select>
        </label>
        <p className={ui.quote} data-testid="disclosure">
          {demo.disclosure}
        </p>
        <label className={ui.field}>
          <span className={ui.label}>Extra words for the AI notice (optional)</span>
          <span className={ui.hint}>Added after the standard notice; it cannot replace it.</span>
          <input
            className={ui.input}
            value={draft.disclosure_text}
            disabled={disabled}
            maxLength={2000}
            onChange={(e) => set("disclosure_text", e.target.value)}
          />
        </label>
        <fieldset className={ui.checks}>
          <legend className={ui.label}>Approved knowledge the host may use</legend>
          {approved.length === 0 && (
            <p className={ui.hint}>No approved knowledge yet. Approve documents in Knowledge.</p>
          )}
          {approved.map((s) => (
            <label key={s.id} className={ui.row}>
              <input
                type="checkbox"
                disabled={disabled}
                checked={draft.knowledge_source_ids.includes(s.id)}
                onChange={(e) =>
                  set(
                    "knowledge_source_ids",
                    e.target.checked
                      ? [...draft.knowledge_source_ids, s.id]
                      : draft.knowledge_source_ids.filter((x) => x !== s.id),
                  )
                }
              />
              {s.title} (v{s.approved_version})
            </label>
          ))}
        </fieldset>
        <label className={ui.field}>
          <span className={ui.label}>Websites the demo may open</span>
          <span className={ui.hint}>
            Comma-separated domains, e.g. demo.example.com. Nothing else can be opened.
          </span>
          <input
            className={ui.input}
            value={draft.tools.allowed_domains.join(", ")}
            disabled={disabled}
            onChange={(e) =>
              set("tools", {
                ...draft.tools,
                allowed_domains: e.target.value
                  .split(",")
                  .map((x) => x.trim().toLowerCase())
                  .filter(Boolean),
              })
            }
          />
        </label>
      </section>

      <section className={`${ui.card} ${ui.form}`} aria-labelledby="access-h">
        <h2 id="access-h" className={ui.h2}>
          Access and recording
        </h2>
        <label className={ui.field}>
          <span className={ui.label}>Seats per session</span>
          <input
            className={ui.input}
            type="number"
            min={1}
            max={50}
            value={draft.access.capacity}
            disabled={disabled}
            onChange={(e) => set("access", { ...draft.access, capacity: Number(e.target.value) })}
          />
        </label>
        <label className={ui.field}>
          <span className={ui.label}>Lobby opens (minutes before)</span>
          <input
            className={ui.input}
            type="number"
            min={0}
            max={60}
            value={draft.access.lobby_minutes}
            disabled={disabled}
            onChange={(e) =>
              set("access", { ...draft.access, lobby_minutes: Number(e.target.value) })
            }
          />
        </label>
        <label className={ui.field}>
          <span className={ui.label}>Late entry allowed (minutes after start)</span>
          <input
            className={ui.input}
            type="number"
            min={0}
            max={60}
            value={draft.access.late_join_minutes}
            disabled={disabled}
            onChange={(e) =>
              set("access", { ...draft.access, late_join_minutes: Number(e.target.value) })
            }
          />
        </label>
        <label className={ui.field}>
          <span className={ui.label}>Guests give</span>
          <select
            className={ui.input}
            value={draft.access.registration}
            disabled={disabled}
            onChange={(e) =>
              set("access", {
                ...draft.access,
                registration: e.target.value as Draft["access"]["registration"],
              })
            }
          >
            <option value="name">Their name only</option>
            <option value="name_email">Name and email</option>
          </select>
        </label>
        <label className={ui.row}>
          <input
            type="checkbox"
            checked={draft.policies.recording}
            disabled={disabled}
            onChange={(e) => set("policies", { ...draft.policies, recording: e.target.checked })}
          />
          Record sessions (off by default; guests are told before joining)
        </label>
        <label className={ui.field}>
          <span className={ui.label}>If the AI host cannot run the demo</span>
          <select
            className={ui.input}
            value={draft.fallback.kind}
            disabled={disabled}
            onChange={(e) =>
              set("fallback", {
                ...draft.fallback,
                kind: e.target.value as Draft["fallback"]["kind"],
              })
            }
          >
            <option value="human">A person takes over</option>
            <option value="static">Share a recorded video or deck</option>
            <option value="none">End the session</option>
          </select>
        </label>
      </section>

      <FlowBuilder demo={demo} editable={editable} onSaved={applied} tenantId={activeTenantId} />
      <AssetPanel demo={demo} editable={editable} onChanged={load} tenantId={activeTenantId} />
      <PreviewPanel demoId={demo.id} tenantId={activeTenantId} />

      <section className={ui.card} aria-labelledby="publish-h">
        <h2 id="publish-h" className={ui.h2}>
          Publish
        </h2>
        <p className={ui.hint}>
          Publishing freezes this version. Sessions keep the version they were booked with; later
          edits become the next version.
        </p>
        {demo.problems.length > 0 ? (
          <ul className={ui.list} aria-label="Fix before publishing" data-testid="problems">
            {demo.problems.map((p) => (
              <li key={`${p.code}-${p.field}`} className={ui.alert}>
                {p.message}
              </li>
            ))}
          </ul>
        ) : (
          <p className={ui.hint}>Ready to publish.</p>
        )}
        {editable && (
          <button
            type="button"
            className={ui.button}
            disabled={demo.problems.length > 0 || dirty || save === "saving"}
            onClick={publish}
          >
            Publish version {(demo.current_version ?? 0) + 1}
          </button>
        )}
        {publishMsg && <p role="status">{publishMsg}</p>}
        {demo.versions.length > 0 && (
          <p className={ui.hint}>
            Published versions: {demo.versions.map((v) => `v${v}`).join(", ")}
          </p>
        )}
      </section>

      {demo.current_version !== null && (
        <LinksPanel demo={demo} tenantId={activeTenantId} role={activeMembership?.role} />
      )}
    </main>
  );
}
