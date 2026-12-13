"use client";

import { useState } from "react";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { ActionsEditor } from "./ActionsEditor";
import { STEP_KINDS, stepKindLabel } from "./format";
import type { Demo, Step, StepKind } from "./types";

export function FlowBuilder({
  demo,
  editable,
  onSaved,
  tenantId,
}: {
  demo: Demo;
  editable: boolean;
  onSaved: (d: Demo) => void;
  tenantId: string | null;
}) {
  const [steps, setSteps] = useState<Step[]>(demo.steps);
  const [dirty, setDirty] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  function update(i: number, patch: Partial<Step>) {
    setSteps((s) => s.map((x, j) => (j === i ? { ...x, ...patch } : x)));
    setDirty(true);
  }
  function move(i: number, by: -1 | 1) {
    setSteps((s) => {
      const next = [...s];
      const j = i + by;
      if (j < 0 || j >= next.length) return s;
      [next[i], next[j]] = [next[j], next[i]];
      return next;
    });
    setDirty(true);
  }

  async function saveFlow() {
    const r = await apiRequest<Demo>("PUT", `/api/v1/demos/${demo.id}/steps`, {
      tenantId,
      body: {
        revision: demo.revision,
        steps: steps.map((s) => ({ kind: s.kind, title: s.title, config: s.config })),
      },
    });
    if (!r.ok) {
      setMsg(
        r.error.code === "STALE_REVISION"
          ? "Someone saved a newer version. Reload the page."
          : r.error.message,
      );
      return;
    }
    setDirty(false);
    setMsg("Flow saved.");
    onSaved(r.data);
  }

  return (
    <section className={ui.card} aria-labelledby="flow-h">
      <h2 id="flow-h" className={ui.h2}>
        Flow
      </h2>
      <p className={ui.hint}>Welcome → Discovery → Sections → Questions → Closing.</p>
      <ol className={ui.steps} aria-label="Demo steps">
        {steps.map((s, i) => (
          <li key={i} className={ui.stack}>
            <div className={ui.row}>
              <select
                className={ui.input}
                aria-label={`Step ${i + 1} kind`}
                value={s.kind}
                disabled={!editable}
                onChange={(e) => update(i, { kind: e.target.value as StepKind })}
              >
                {STEP_KINDS.map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </select>
              <input
                className={ui.input}
                aria-label={`Step ${i + 1} title`}
                value={s.title}
                maxLength={120}
                disabled={!editable}
                onChange={(e) => update(i, { title: e.target.value })}
              />
              {editable && (
                <>
                  <button
                    type="button"
                    className={`${ui.button} ${ui.secondary}`}
                    onClick={() => move(i, -1)}
                    aria-label={`Move step ${i + 1} up`}
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    className={`${ui.button} ${ui.secondary}`}
                    onClick={() => move(i, 1)}
                    aria-label={`Move step ${i + 1} down`}
                  >
                    ↓
                  </button>
                  <button
                    type="button"
                    className={`${ui.button} ${ui.secondary}`}
                    onClick={() => {
                      setSteps((x) => x.filter((_, j) => j !== i));
                      setDirty(true);
                    }}
                    aria-label={`Remove step ${i + 1}`}
                  >
                    Remove
                  </button>
                </>
              )}
            </div>
            <textarea
              className={ui.input}
              aria-label={`What the host says or shows in step ${i + 1}`}
              value={s.config.text ?? s.config.prompt ?? ""}
              disabled={!editable}
              maxLength={2000}
              onChange={(e) =>
                update(i, {
                  config:
                    s.kind === "discovery"
                      ? { ...s.config, prompt: e.target.value }
                      : { ...s.config, text: e.target.value },
                })
              }
            />
            {s.kind === "section" && (
              <div className={ui.row}>
                <select
                  className={ui.input}
                  aria-label={`File shown in step ${i + 1}`}
                  value={s.config.asset_id ?? ""}
                  disabled={!editable}
                  onChange={(e) =>
                    update(i, { config: { ...s.config, asset_id: e.target.value || undefined } })
                  }
                >
                  <option value="">No file</option>
                  {demo.assets.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.filename}
                    </option>
                  ))}
                </select>
                <input
                  className={ui.input}
                  aria-label={`Web page opened in step ${i + 1}`}
                  placeholder="https://demo.example.com/page (allowed sites only)"
                  value={s.config.url ?? ""}
                  disabled={!editable}
                  onChange={(e) =>
                    update(i, { config: { ...s.config, url: e.target.value || undefined } })
                  }
                />
                <ActionsEditor
                  step={i + 1}
                  actions={s.config.actions ?? []}
                  editable={editable}
                  onChange={(actions) =>
                    update(i, {
                      config: { ...s.config, actions: actions.length ? actions : undefined },
                    })
                  }
                />
              </div>
            )}
            <span className={ui.hint}>{stepKindLabel(s.kind)}</span>
          </li>
        ))}
      </ol>
      {editable && (
        <div className={ui.row}>
          <button
            type="button"
            className={`${ui.button} ${ui.secondary}`}
            onClick={() => {
              setSteps((s) => [...s, { kind: "section", title: "New section", config: {} }]);
              setDirty(true);
            }}
          >
            Add a section
          </button>
          <button type="button" className={ui.button} disabled={!dirty} onClick={saveFlow}>
            Save flow
          </button>
          {dirty && <span className={ui.hint}>Unsaved flow changes</span>}
        </div>
      )}
      {msg && <p role="status">{msg}</p>}
    </section>
  );
}
