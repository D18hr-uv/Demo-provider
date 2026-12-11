import { afterEach, describe, expect, it, vi } from "vitest";
import { apiGet, apiRequest } from "@/lib/api/client";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => vi.unstubAllGlobals());

describe("list metadata", () => {
  it("exposes envelope meta such as totals", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(jsonResponse(200, { data: [], meta: { request_id: "r", total: 42 } })),
    );
    const r = await apiGet<unknown[]>("/api/v1/leads");
    expect(r.ok && r.meta.total).toBe(42);
  });
});

describe("apiGet", () => {
  it("parses a success envelope", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          jsonResponse(200, { data: { status: "ready" }, meta: { request_id: "rid-1" } }),
        ),
    );
    const r = await apiGet<{ status: string }>("/ready");
    expect(r).toEqual({
      ok: true,
      data: { status: "ready" },
      requestId: "rid-1",
      meta: { request_id: "rid-1" },
    });
  });

  it("parses an error envelope", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(503, {
          error: { code: "DEPENDENCY_UNAVAILABLE", message: "down", details: [] },
          meta: { request_id: "rid-2" },
        }),
      ),
    );
    const r = await apiGet("/ready");
    expect(r).toEqual({
      ok: false,
      status: 503,
      error: { code: "DEPENDENCY_UNAVAILABLE", message: "down", fields: {} },
      requestId: "rid-2",
    });
  });

  it("maps a network failure to NETWORK_ERROR", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    const r = await apiGet("/ready");
    expect(r.ok).toBe(false);
    if (!r.ok) {
      expect(r.error.code).toBe("NETWORK_ERROR");
      expect(r.requestId).toBeNull();
    }
  });

  it("maps a non-JSON response to INVALID_RESPONSE", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>", { status: 502 })));
    const r = await apiGet("/ready");
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error.code).toBe("INVALID_RESPONSE");
  });

  it("gives up after the timeout with TIMEOUT", async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        (_url: string, init?: RequestInit) =>
          new Promise<Response>((_resolve, reject) => {
            init?.signal?.addEventListener("abort", () =>
              reject(new DOMException("aborted", "AbortError")),
            );
          }),
      ),
    );
    const pending = apiGet("/ready", undefined, { timeoutMs: 5000 });
    await vi.advanceTimersByTimeAsync(5000);
    const r = await pending;
    vi.useRealTimers();
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error.code).toBe("TIMEOUT");
  });
});

describe("apiRequest", () => {
  it("sends JSON body, credentials and the tenant header", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(jsonResponse(201, { data: { id: "b1" }, meta: { request_id: "r" } }));
    vi.stubGlobal("fetch", fetchMock);
    const r = await apiRequest<{ id: string }>("POST", "/api/v1/businesses", {
      body: { display_name: "X" },
      tenantId: "t-1",
    });
    expect(r).toEqual({ ok: true, data: { id: "b1" }, requestId: "r", meta: { request_id: "r" } });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/businesses");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect(init.body).toBe(JSON.stringify({ display_name: "X" }));
    const headers = new Headers(init.headers);
    expect(headers.get("X-Tenant-ID")).toBe("t-1");
    expect(headers.get("Content-Type")).toBe("application/json");
  });

  it("returns field details on validation errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(422, {
          error: {
            code: "VALIDATION_ERROR",
            message: "bad",
            details: [
              { code: "VALUE_ERROR", field: "timezone", message: "Enter a valid IANA timezone" },
            ],
          },
          meta: { request_id: "r" },
        }),
      ),
    );
    const r = await apiRequest("POST", "/api/v1/businesses", { body: {} });
    expect(r.ok).toBe(false);
    if (!r.ok) {
      expect(r.status).toBe(422);
      expect(r.error.fields).toEqual({ timezone: "Enter a valid IANA timezone" });
    }
  });
});

describe("apiRequest with FormData", () => {
  it("sends the form unchanged and lets the browser set the multipart boundary", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(jsonResponse(202, { data: { id: "s1" }, meta: { request_id: "r" } }));
    vi.stubGlobal("fetch", fetchMock);
    const form = new FormData();
    form.set("title", "Doc");
    await apiRequest("POST", "/api/v1/knowledge/sources", { body: form, tenantId: "t1" });
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(init.body).toBe(form);
    expect(new Headers(init.headers).has("Content-Type")).toBe(false);
    expect(new Headers(init.headers).get("X-Tenant-ID")).toBe("t1");
  });
});
