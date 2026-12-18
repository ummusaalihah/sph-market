import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";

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
});
