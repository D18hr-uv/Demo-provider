"use client";

import { useCallback, useEffect, useState } from "react";
import { apiGet, type ApiResult } from "@/lib/api/client";
import styles from "./ApiStatus.module.css";

type Readiness = { status: string; checks: Record<string, string> };

export function ApiStatus() {
  const [result, setResult] = useState<ApiResult<Readiness> | null>(null);

  const check = useCallback(async () => {
    setResult(null);
    setResult(await apiGet<Readiness>("/ready", { cache: "no-store" }));
  }, []);

  useEffect(() => {
    let cancelled = false;
    apiGet<Readiness>("/ready", { cache: "no-store" }).then((r) => {
      if (!cancelled) setResult(r);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const state = result === null ? "" : result.ok ? styles.ready : styles.down;
  const label =
    result === null
      ? "Checking API…"
      : result.ok
        ? "API ready"
        : `API not ready — ${result.error.code}`;

  return (
    <section className={`${styles.card} ${state}`} aria-live="polite" data-testid="api-status">
      <div className={styles.row}>
        <span className={styles.dot} aria-hidden="true" />
        <span>{label}</span>
      </div>
      {result?.ok && <p className={styles.meta}>database: {result.data.checks.database}</p>}
      {result?.requestId && <p className={styles.meta}>request_id: {result.requestId}</p>}
      <button type="button" className={styles.button} onClick={check}>
        Re-check
      </button>
    </section>
  );
}
