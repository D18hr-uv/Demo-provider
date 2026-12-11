"use client";

import { useState, type FormEvent } from "react";
import { Field, SelectField } from "@/components/ui/Field";
import ui from "@/components/ui/ui.module.css";
import type { Business } from "@/features/businesses/types";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { AGENT_ROLES, PRESETS, type Agent } from "./types";

type Props = {
  tenantId: string;
  agent?: Agent;
  readOnly?: boolean;
  onSaved: (agent: Agent) => void;
};

export function AgentForm({ tenantId, agent, readOnly, onSaved }: Props) {
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const businesses = useTenantData<Business[]>(tenantId, agent ? null : "/api/v1/businesses");

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const get = (k: string) => String(form.get(k) ?? "").trim();
    const body: Record<string, string | null> = {
      name: get("name"),
      role: get("role"),
      objective: get("objective"),
      language: get("language") || "en",
      tone: get("tone") || null,
      autonomy_preset: get("autonomy_preset"),
    };
    if (agent) {
      body.status = get("status");
      body.disclosure = get("disclosure") || agent.disclosure;
    } else if (get("business_id")) {
      body.business_id = get("business_id");
    }
    const clientErrors: Record<string, string> = {};
    if (!body.name) clientErrors.name = "Name is required.";
    if (!body.objective) clientErrors.objective = "Describe what this agent is for.";
    setErrors(clientErrors);
    if (Object.keys(clientErrors).length > 0) {
      setMessage("Please fix the highlighted fields.");
      return;
    }
    setBusy(true);
    const r = agent
      ? await apiRequest<Agent>("PATCH", `/api/v1/agents/${agent.id}`, { tenantId, body })
      : await apiRequest<Agent>("POST", "/api/v1/agents", { tenantId, body });
    setBusy(false);
    if (!r.ok) {
      setErrors(r.error.fields);
      setMessage(r.error.message);
      return;
    }
    setMessage(null);
    onSaved(r.data);
  }

  return (
    <form
      className={`${ui.card} ${ui.form}`}
      onSubmit={onSubmit}
      noValidate
      aria-label="Agent profile"
    >
      {message && (
        <p className={ui.alert} role="alert">
          {message}
        </p>
      )}
      <fieldset disabled={readOnly || busy} className={ui.form}>
        <div className={ui.grid2}>
          <Field
            label="Name"
            name="name"
            required
            error={errors.name}
            defaultValue={agent?.name}
            maxLength={80}
          />
          <SelectField
            label="Role"
            name="role"
            defaultValue={agent?.role ?? "research"}
            options={AGENT_ROLES}
          />
        </div>
        <Field
          label="Objective"
          name="objective"
          required
          multiline
          error={errors.objective}
          defaultValue={agent?.objective}
          maxLength={1000}
        />
        <div className={ui.grid2}>
          <Field
            label="Language"
            name="language"
            error={errors.language}
            defaultValue={agent?.language ?? "en"}
          />
          <Field label="Tone" name="tone" error={errors.tone} defaultValue={agent?.tone ?? ""} />
        </div>
        <SelectField
          label="Autonomy"
          name="autonomy_preset"
          defaultValue={agent?.autonomy_preset ?? "assistant"}
          options={PRESETS}
          hint="
            A preset is a starting point. It never bypasses tool grants.
          "
        />
        {agent ? (
          <>
            <Field
              label="Identity disclosure"
              name="disclosure"
              defaultValue={agent.disclosure}
              hint="What the agent says about being an AI."
              maxLength={300}
            />
            <SelectField
              label="Status"
              name="status"
              defaultValue={agent.status}
              options={[
                ["draft", "Draft"],
                ["active", "Active"],
                ["paused", "Paused"],
              ]}
            />
          </>
        ) : (
          <SelectField
            label="Works for"
            name="business_id"
            defaultValue=""
            options={[
              ["", "The whole workspace"],
              ...(businesses.result?.ok
                ? businesses.result.data.map((b) => [b.id, b.display_name] as const)
                : []),
            ]}
          />
        )}
        {!readOnly && (
          <div>
            <button className={ui.button}>{agent ? "Save agent" : "Create agent"}</button>
          </div>
        )}
      </fieldset>
    </form>
  );
}
