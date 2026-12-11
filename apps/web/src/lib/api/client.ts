/** Thin client for the AI Sales Workforce API's standard envelopes. */

export type ApiError = { code: string; message: string };

export type ApiResult<T> =
  | { ok: true; data: T; requestId: string }
  | { ok: false; error: ApiError; requestId: string | null };

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

type Envelope<T> = {
  data?: T;
  error?: ApiError & { details?: unknown[] };
  meta?: { request_id?: string };
};

export const DEFAULT_TIMEOUT_MS = 10_000;

export async function apiGet<T>(
  path: string,
  init?: RequestInit,
  { timeoutMs = DEFAULT_TIMEOUT_MS }: { timeoutMs?: number } = {},
): Promise<ApiResult<T>> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      method: "GET",
      signal: controller.signal,
    });
  } catch {
    if (controller.signal.aborted) {
      return {
        ok: false,
        error: { code: "TIMEOUT", message: "The API did not respond in time." },
        requestId: null,
      };
    }
    return {
      ok: false,
      error: { code: "NETWORK_ERROR", message: "The API could not be reached." },
      requestId: null,
    };
  } finally {
    clearTimeout(timer);
  }

  let body: Envelope<T>;
  try {
    body = (await response.json()) as Envelope<T>;
  } catch {
    return {
      ok: false,
      error: { code: "INVALID_RESPONSE", message: "The API returned an unexpected response." },
      requestId: response.headers.get("X-Request-ID"),
    };
  }

  const requestId = body.meta?.request_id ?? response.headers.get("X-Request-ID");
  if (response.ok && body.data !== undefined && requestId) {
    return { ok: true, data: body.data, requestId };
  }
  if (body.error) {
    return {
      ok: false,
      error: { code: body.error.code, message: body.error.message },
      requestId: requestId ?? null,
    };
  }
  return {
    ok: false,
    error: { code: "INVALID_RESPONSE", message: "The API returned an unexpected response." },
    requestId: requestId ?? null,
  };
}
