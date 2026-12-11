"use client";

import { useState, type FormEvent } from "react";
import { SelectField } from "@/components/ui/Field";
import ui from "@/components/ui/ui.module.css";
import { apiRequest, type ApiResult } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import type { Agent, Decision, Tool } from "./types";

const OUTCOME_LABEL: Record<Decision["outcome"], string> = {
  ALLOW: "Allowed",
  DENY: "Denied",
  REQUIRE_APPROVAL: "Needs human approval",
};

/** Dry-run: asks the policy service what would happen. Nothing is executed. */
export function PolicyTester({ tenantId, agent }: { tenantId: string; agent: Agent }) {
  const tools = useTenantData<Tool[]>(tenantId, "/api/v1/tools");
  const [result, setResult] = useState<ApiResult<Decision> | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    const r = await apiRequest<Decision>("POST", "/api/v1/governance/evaluate", {
      tenantId,
      body: { agent_id: agent.id, tool_name: String(form.get("tool_name")) },
    });
    setBusy(false);
    setResult(r);
  }

  return (
    <section className={ui.card} aria-labelledby="policy-h">
      <h2 id="policy-h" className={ui.h2}>
        Test an action
      </h2>
      <p className={ui.hint}>
        Ask the policy engine whether this agent may use a tool right now. Nothing is sent; the
        decision is recorded with its reasons.
      </p>
      <form onSubmit={onSubmit} className={ui.row}>
        <SelectField
          label="Tool"
          name="tool_name"
          options={tools.result?.ok ? tools.result.data.map((t) => [t.name, t.name] as const) : []}
        />
        <button className={ui.button} disabled={busy}>
          Check policy
        </button>
      </form>
      <div role="status" aria-live="polite">
        {result &&
          (result.ok ? (
            <p data-testid="policy-result">
              <span
                className={`${ui.badge} ${
                  result.data.outcome === "ALLOW"
                    ? ui.badgeAllow
                    : result.data.outcome === "DENY"
                      ? ui.badgeDeny
                      : ui.badgeWarn
                }`}
              >
                {OUTCOME_LABEL[result.data.outcome]}
              </span>{" "}
              <code>{result.data.reason_codes.join(", ")}</code>{" "}
              <span className={ui.hint}>
                policy {result.data.policy_version} · agent v{result.data.agent_version}
              </span>
            </p>
          ) : (
            <p className={ui.alert}>{result.error.message}</p>
          ))}
      </div>
    </section>
  );
}
