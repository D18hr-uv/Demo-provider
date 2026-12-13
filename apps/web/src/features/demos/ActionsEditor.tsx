"use client";

import ui from "@/components/ui/ui.module.css";
import {
  ACTION_TYPES,
  type ActionType,
  addAction,
  changeType,
  type DemoAction,
  MAX_ACTIONS,
} from "./actions";

/** Per-step list of browser actions the AI host performs, in order (P10-03). */
export function ActionsEditor({
  step,
  actions,
  editable,
  onChange,
}: {
  step: number;
  actions: DemoAction[];
  editable: boolean;
  onChange: (next: DemoAction[]) => void;
}) {
  function set(i: number, a: DemoAction) {
    onChange(actions.map((x, j) => (j === i ? a : x)));
  }
  return (
    <fieldset className={ui.stack} data-testid={`actions-${step}`}>
      <legend className={ui.label}>
        Browser actions ({actions.length}/{MAX_ACTIONS})
      </legend>
      <p className={ui.hint}>
        The AI does these in the sample product (or an allowed site) and shows a screenshot after
        each one.
      </p>
      {actions.map((a, i) => (
        <div key={i} className={ui.row}>
          <select
            className={ui.input}
            aria-label={`Action ${i + 1} of step ${step}`}
            value={a.type}
            disabled={!editable}
            onChange={(e) => set(i, changeType(a, e.target.value as ActionType))}
          >
            {ACTION_TYPES.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
          {a.type === "open" ? (
            <input
              className={ui.input}
              aria-label={`Address for action ${i + 1} of step ${step}`}
              value={a.url}
              maxLength={2000}
              disabled={!editable}
              onChange={(e) => set(i, { ...a, url: e.target.value })}
            />
          ) : (
            <input
              className={ui.input}
              aria-label={`Element for action ${i + 1} of step ${step}`}
              placeholder="[data-demo=approve]"
              value={a.target}
              maxLength={200}
              disabled={!editable}
              onChange={(e) => set(i, { ...a, target: e.target.value })}
            />
          )}
          {a.type === "fill" && (
            <input
              className={ui.input}
              aria-label={`Text typed by action ${i + 1} of step ${step}`}
              value={a.value}
              maxLength={200}
              disabled={!editable}
              onChange={(e) => set(i, { ...a, value: e.target.value })}
            />
          )}
          <input
            className={ui.input}
            aria-label={`Caption name for action ${i + 1} of step ${step}`}
            placeholder="what guests see, e.g. the Approve button"
            value={a.label}
            maxLength={80}
            disabled={!editable}
            onChange={(e) => set(i, { ...a, label: e.target.value })}
          />
          {editable && (
            <button
              type="button"
              className={`${ui.button} ${ui.secondary}`}
              aria-label={`Remove action ${i + 1} of step ${step}`}
              onClick={() => onChange(actions.filter((_, j) => j !== i))}
            >
              Remove
            </button>
          )}
        </div>
      ))}
      {editable && actions.length < MAX_ACTIONS && (
        <button
          type="button"
          className={`${ui.button} ${ui.secondary}`}
          onClick={() => onChange(addAction(actions))}
        >
          Add a browser action
        </button>
      )}
    </fieldset>
  );
}
