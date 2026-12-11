/** Client for the AI Sales Workforce API's standard envelopes. Same-origin via Next.js rewrites. */

export type ApiError = {
  code: string;
  message: string;
  /** Field name → message, from VALIDATION_ERROR details. */
  fields: Record<string, string>;
};

export type ApiResult<T> =
  | { ok: true; data: T; requestId: string; meta: Record<string, unknown> }
  | { ok: false; status: number | null; error: ApiError; requestId: string | null };

export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export type RequestOptions = {
  body?: unknown;
  tenantId?: string | null;
  timeoutMs?: number;
  init?: RequestInit;
};

/** Empty in the browser: /api/v1, /health and /ready are proxied by next.config.ts. */
export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "";
export const DEFAULT_TIMEOUT_MS = 10_000;

type Envelope<T> = {
  data?: T;
  error?: {
    code: string;
    message: string;
    details?: Array<{ field?: string; message?: string }>;
  };
  meta?: { request_id?: string; [key: string]: unknown };
};

function failure(
  status: number | null,
  code: string,
  message: string,
  requestId: string | null,
  fields: Record<string, string> = {},
): ApiResult<never> {
  return { ok: false, status, error: { code, message, fields }, requestId };
}

export async function apiRequest<T>(
  method: HttpMethod,
  path: string,
  { body, tenantId, timeoutMs = DEFAULT_TIMEOUT_MS, init }: RequestOptions = {},
): Promise<ApiResult<T>> {
  const headers = new Headers(init?.headers);
  const isForm = typeof FormData !== "undefined" && body instanceof FormData;
  // FormData: the browser sets multipart/form-data with its boundary.
  if (body !== undefined && !isForm) headers.set("Content-Type", "application/json");
  if (tenantId) headers.set("X-Tenant-ID", tenantId);

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      method,
      headers,
      credentials: "include",
      body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
      signal: controller.signal,
    });
  } catch {
    if (controller.signal.aborted) {
      return failure(null, "TIMEOUT", "The API did not respond in time.", null);
    }
    return failure(null, "NETWORK_ERROR", "The API could not be reached.", null);
  } finally {
    clearTimeout(timer);
  }

  let envelope: Envelope<T>;
  try {
    envelope = (await response.json()) as Envelope<T>;
  } catch {
    return failure(
      response.status,
      "INVALID_RESPONSE",
      "The API returned an unexpected response.",
      response.headers.get("X-Request-ID"),
    );
  }

  const requestId = envelope.meta?.request_id ?? response.headers.get("X-Request-ID");
  if (response.ok && envelope.data !== undefined && requestId) {
    return { ok: true, data: envelope.data, requestId, meta: envelope.meta ?? {} };
  }
  if (envelope.error) {
    const fields: Record<string, string> = {};
    for (const d of envelope.error.details ?? []) {
      if (d.field && !(d.field in fields)) fields[d.field] = d.message ?? "Invalid value";
    }
    return failure(
      response.status,
      envelope.error.code,
      envelope.error.message,
      requestId ?? null,
      fields,
    );
  }
  return failure(
    response.status,
    "INVALID_RESPONSE",
    "The API returned an unexpected response.",
    requestId ?? null,
  );
}

export function apiGet<T>(
  path: string,
  init?: RequestInit,
  { timeoutMs }: { timeoutMs?: number } = {},
): Promise<ApiResult<T>> {
  return apiRequest<T>("GET", path, { init, timeoutMs });
}
