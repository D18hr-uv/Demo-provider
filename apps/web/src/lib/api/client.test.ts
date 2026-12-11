import { afterEach, describe, expect, it, vi } from "vitest";
import { apiGet } from "@/lib/api/client";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => vi.unstubAllGlobals());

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
    expect(r).toEqual({ ok: true, data: { status: "ready" }, requestId: "rid-1" });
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
      error: { code: "DEPENDENCY_UNAVAILABLE", message: "down" },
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
});
