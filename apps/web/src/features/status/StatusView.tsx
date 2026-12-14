"use client";

import ui from "@/components/ui/ui.module.css";
import { useSession } from "@/features/session/SessionProvider";
import { useTenantData } from "@/lib/api/useTenantData";
import { ModeBadge } from "./ModeBadge";
import { countByStatus, LABEL_TEXT, SERVICE_NAMES, type StatusData } from "./status";

export function StatusView() {
  const { activeTenantId } = useSession();
  const data = useTenantData<StatusData>(activeTenantId, "/api/v1/capabilities");
  if (!data.result) return <main className={ui.page}>Loading the prototype status…</main>;
  if (!data.result.ok)
    return (
      <main className={ui.page}>
        <p role="alert">{data.result.error.message}</p>
      </main>
    );
  const d = data.result.data;
  const counts = countByStatus(d.capabilities);
  return (
    <main className={`${ui.page} ${ui.stack}`}>
      <h1 className={ui.h1}>What is real in this prototype</h1>
      <p className={ui.muted}>
        Every capability carries exactly one label. A screen existing does not make a capability
        live.
      </p>
      <section className={ui.card} aria-labelledby="env">
        <h2 id="env">Demo environment right now</h2>
        <ul className={ui.list} data-testid="environment">
          {Object.entries(d.environment).map(([k, v]) => (
            <li key={k}>
              {SERVICE_NAMES[k] ?? k}:{" "}
              <span className={v === "up" ? ui.badgeAllow : ui.badgeDeny}>
                {v === "up" ? "running" : "not reachable"}
              </span>
            </li>
          ))}
        </ul>
      </section>
      <section className={ui.card} aria-labelledby="labels">
        <h2 id="labels">Labels</h2>
        <dl className={ui.meta}>
          {Object.entries(LABEL_TEXT).map(([k, v]) => (
            <div key={k}>
              <dt>
                <ModeBadge mode={k} /> {counts[k] ?? 0}
              </dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      </section>
      <section className={ui.card} aria-labelledby="matrix">
        <h2 id="matrix">Capability truth matrix</h2>
        <div className={ui.tableWrap}>
          <table className={ui.table} data-testid="capability-matrix">
            <thead>
              <tr>
                <th scope="col">ID</th>
                <th scope="col">Capability</th>
                <th scope="col">Status</th>
                <th scope="col">Limitation now</th>
                <th scope="col">Funded target</th>
              </tr>
            </thead>
            <tbody>
              {d.capabilities.map((c) => (
                <tr key={c.id}>
                  <td>{c.id}</td>
                  <td>{c.name}</td>
                  <td>
                    <ModeBadge mode={c.status} />
                  </td>
                  <td>{c.limitation}</td>
                  <td>{c.production_target}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </main>
  );
}
