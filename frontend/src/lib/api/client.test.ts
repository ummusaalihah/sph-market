import { describe, expect, it, vi } from "vitest";
import { ApiClient, ApiError } from "./client";

const token = (value: string) => new Response(JSON.stringify({ access_token: value, token_type: "bearer", expires_in: 900 }), { status: 200 });
const unauthorized = () => new Response(JSON.stringify({ error: { code: "HTTP_ERROR", message: "Unauthorized", request_id: "req_1" } }), { status: 401 });

describe("ApiClient authentication", () => {
  it("calls the browser fetch with its required global receiver", async () => {
    const browserFetch = vi.fn(function (this: typeof globalThis, input: RequestInfo | URL) {
      expect(this).toBe(globalThis);
      expect(input).toBe("/api/v1/auth/refresh");
      return Promise.resolve(token("restored"));
    });
    vi.stubGlobal("fetch", browserFetch);
    try {
      expect(await new ApiClient().restore()).toBe(true);
      expect(browserFetch).toHaveBeenCalledOnce();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("restores a session through the cookie refresh endpoint", async () => {
    const transport = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith("/refresh")) return token("restored");
      expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer restored");
      return new Response(JSON.stringify({ username: "worker" }), { status: 200 });
    });
    const client = new ApiClient(transport as typeof fetch);
    await client.restore();
    expect(await client.request<{ username: string }>("/auth/me")).toEqual({ username: "worker" });
    expect(transport.mock.calls[0]?.[1]?.credentials).toBe("same-origin");
  });

  it("shares one refresh for concurrent reads and retries each once", async () => {
    let refreshes = 0;
    let resolveRefresh!: (response: Response) => void;
    const refreshGate = new Promise<Response>(resolve => { resolveRefresh = resolve; });
    const transport = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith("/auth/refresh")) { refreshes++; return refreshGate; }
      return new Headers(init?.headers).get("Authorization") === "Bearer new" ? new Response("{}") : unauthorized();
    });
    const client = new ApiClient(transport as typeof fetch);
    const a = client.request("/orders");
    const b = client.request("/payments");
    await vi.waitFor(() => expect(refreshes).toBe(1));
    resolveRefresh(token("new"));
    await Promise.all([a, b]);
    expect(refreshes).toBe(1);
    expect(transport).toHaveBeenCalledTimes(5);
  });

  it("does not replay writes after unauthorized", async () => {
    const transport = vi.fn(async () => unauthorized());
    const client = new ApiClient(transport as typeof fetch);
    const expired = vi.fn();
    client.setToken("expired");
    client.setUnauthorizedHandler(expired);
    await expect(client.request("/orders", { method: "POST" })).rejects.toBeInstanceOf(ApiError);
    expect(transport).toHaveBeenCalledTimes(1);
    expect(client.hasToken()).toBe(false);
    expect(expired).toHaveBeenCalledOnce();
  });

  it("clears local token before backend logout", async () => {
    const transport = vi.fn<typeof fetch>(async () => new Response(null, { status: 204 }));
    const client = new ApiClient(transport);
    client.setToken("private");
    await client.logout();
    expect(client.hasToken()).toBe(false);
    expect(new Headers(transport.mock.calls[0]?.[1]?.headers).has("Authorization")).toBe(false);
  });

  it("preserves backend request IDs", async () => {
    const client = new ApiClient(vi.fn(async () => unauthorized()) as typeof fetch);
    await expect(client.request("/orders", { method: "POST" })).rejects.toMatchObject({ requestId: "req_1", status: 401 });
  });

  it("downloads with bearer auth after one shared refresh and preserves errors", async () => {
    const transport = vi.fn<typeof fetch>(async (input, init) => {
      const path = String(input);
      if (path.endsWith("/auth/refresh")) return token("renewed");
      if (new Headers(init?.headers).get("Authorization") !== "Bearer renewed") return unauthorized();
      if (path.endsWith(".xlsx")) return new Response(JSON.stringify({ error: { code: "EXPORT_LIMIT", message: "Narrow filters", request_id: "req_export" } }), { status: 413 });
      return new Response("csv,data", { status: 200, headers: { "Content-Type": "text/csv" } });
    });
    const client = new ApiClient(transport);
    const blob = await client.download("/admin/reports/orders/export");
    expect(await blob.text()).toBe("csv,data");
    expect(transport.mock.calls.filter(([path]) => String(path).endsWith("/auth/refresh"))).toHaveLength(1);
    expect(await client.download("/admin/reports/orders/export.xlsx").catch(error => error)).toMatchObject({ status: 413, requestId: "req_export" });
  });

  it("clears the token after password change and logout-all, but keeps it after a wrong current password", async () => {
    const transport = vi.fn<typeof fetch>(async (input, init) => {
      if (String(input).endsWith("/change-password") && JSON.parse(String(init?.body)).current_password === "wrong") return unauthorized();
      return new Response(null, { status: 204 });
    });
    const client = new ApiClient(transport);
    client.setToken("active");
    await expect(client.changePassword("wrong", "replacement-password")).rejects.toBeInstanceOf(ApiError);
    expect(client.hasToken()).toBe(true);
    await client.changePassword("correct", "replacement-password");
    expect(client.hasToken()).toBe(false);
    client.setToken("another");
    await client.logoutAll();
    expect(client.hasToken()).toBe(false);
  });
});
