"use client";

import { useCallback, useEffect, useState } from "react";
import { apiRequest, type ApiResult } from "./client";

/**
 * Loads a tenant-scoped resource. Results from a previous tenant or path are never shown:
 * `result` is null until the response for the current (tenant, path) arrives.
 */
export function useTenantData<T>(tenantId: string | null, path: string | null) {
  const [state, setState] = useState<{ key: string; r: ApiResult<T> } | null>(null);
  const [nonce, setNonce] = useState(0);
  const key = `${tenantId}|${path}|${nonce}`;

  useEffect(() => {
    if (!tenantId || !path) return;
    let cancelled = false;
    apiRequest<T>("GET", path, { tenantId }).then((r) => {
      if (!cancelled) setState({ key, r });
    });
    return () => {
      cancelled = true;
    };
  }, [tenantId, path, key]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const result =
    state && state.key.split("|").slice(0, 2).join("|") === `${tenantId}|${path}` ? state.r : null;
  return { result, reload };
}
