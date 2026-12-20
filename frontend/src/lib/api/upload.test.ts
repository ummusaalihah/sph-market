import { describe, expect, it, vi } from "vitest";
import { ApiClient, ApiError } from "./client";

describe("multipart API uploads", () => {
  it("lets the browser set the multipart boundary and retains bearer auth", async () => {
    const transport = vi.fn<typeof fetch>(async (_input, init) => {
      const headers = new Headers(init?.headers);
      expect(headers.get("Content-Type")).toBeNull();
      expect(headers.get("Authorization")).toBe("Bearer staff-token");
      expect(init?.body).toBeInstanceOf(FormData);
      return new Response("{}", { status: 201 });
    });
    const client = new ApiClient(transport);
    client.setToken("staff-token");
    const body = new FormData();
    body.append("file", new Blob(["image"], { type: "image/png" }), "product.png");
    await client.request("/admin/products/product-id/images/upload", { method: "POST", body });
    expect(transport).toHaveBeenCalledOnce();
  });

  it("refreshes and retries an upload after an expired access token", async () => {
    const transport = vi.fn<typeof fetch>(async (input, init) => {
      if (String(input).endsWith("/auth/refresh")) {
        return new Response(JSON.stringify({ access_token: "renewed", token_type: "bearer", expires_in: 900 }), { status: 200 });
      }
      const authorization = new Headers(init?.headers).get("Authorization");
      if (authorization === "Bearer expired-token") {
        return new Response(JSON.stringify({ error: { code: "HTTP_ERROR", message: "Unauthorized" } }), { status: 401 });
      }
      expect(authorization).toBe("Bearer renewed");
      expect(init?.body).toBeInstanceOf(FormData);
      return new Response("{}", { status: 201 });
    });
    const client = new ApiClient(transport);
    client.setToken("expired-token");
    const body = new FormData();
    body.append("file", new Blob(["image"], { type: "image/png" }), "product.png");

    await client.request("/admin/products/product-id/images/upload", { method: "POST", body }, { retryOnAuthRefresh: true });

    expect(transport.mock.calls.map(([path]) => String(path))).toEqual([
      "/api/v1/admin/products/product-id/images/upload",
      "/api/v1/auth/refresh",
      "/api/v1/admin/products/product-id/images/upload",
    ]);
  });

  it("keeps the original unauthorized error if session refresh fails", async () => {
    const transport = vi.fn<typeof fetch>(async (_input, init) => {
      if (String(_input).endsWith("/auth/refresh")) {
        return new Response(JSON.stringify({ error: { code: "HTTP_ERROR", message: "Unauthorized" } }), { status: 401 });
      }
      expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer expired-token");
      return new Response(JSON.stringify({ error: { code: "HTTP_ERROR", message: "Unauthorized" } }), { status: 401 });
    });
    const client = new ApiClient(transport);
    const unauthorized = vi.fn();
    client.setToken("expired-token");
    client.setUnauthorizedHandler(unauthorized);

    await expect(client.request(
      "/admin/products/product-id/images/upload",
      { method: "POST", body: new FormData() },
      { retryOnAuthRefresh: true },
    )).rejects.toBeInstanceOf(ApiError);

    expect(transport).toHaveBeenCalledTimes(2);
    expect(client.hasToken()).toBe(false);
    expect(unauthorized).toHaveBeenCalledOnce();
  });
});
