import { describe, it, expect, vi } from "vitest";
import { api } from "@/lib/api/client";
import { checkoutURL, decimal, kobo, guest, wat } from "./journey";
import { paymentReturnReference } from "./contracts";

describe("storefront payment boundaries", () => {
  it("rejects ambiguous or missing references including duplicate keys", () => {
    for (const q of [
      "reference=A&trxref=B",
      "reference=A&reference=B",
      "reference=&trxref=B",
      "reference=a%2Fb",
      "",
    ])
      expect(paymentReturnReference(new URLSearchParams(q))).toBe("");
    expect(paymentReturnReference(new URLSearchParams("trxref=PAY-09&reference=PAY-09"))).toBe("PAY-09");
  });
  it("only navigates to a validated Paystack origin", () => {
    for (const u of [
      "https://checkout.paystack.com.example.org/",
      "https://checkout.paystack.com@elsewhere.test/",
      "http://checkout.paystack.com/x",
      "javascript:alert(1)",
      "https://checkout.paystack.com:1234/x",
    ])
      expect(() => checkoutURL(u, "test")).toThrow();
    expect(checkoutURL("https://checkout.paystack.com/token", "test")).toBe(
      "https://checkout.paystack.com/token",
    );
  });
  it("uses kobo for totals and Lagos for cutoffs", () => {
    expect(decimal(kobo("4200.00") + kobo("165.49"))).toBe("4365.49");
    expect(kobo("2.123")).toBe(-1);
    expect(wat("2026-01-01T23:30:00Z")).toMatch(/2 Jan 2026.*WAT/);
  });
  it("keeps proof out of the URL and staff headers and propagates Retry-After", async () => {
    const transport = vi.fn<typeof fetch>(
      async () => new Response("{}", { status: 429, headers: { "Retry-After": "49" } }),
    );
    vi.stubGlobal("fetch", transport);
    api.setToken("staff");
    try {
      await expect(guest("track", { phone_number: "08012345678" })).rejects.toMatchObject({
        status: 429,
        retryAfter: 49,
      });
      const [path, init] = transport.mock.calls[0];
      expect(path).toBe("/api/v1/guest/track");
      const headers = new Headers(init?.headers);
      expect(headers.has("Authorization")).toBe(false);
      expect(headers.get("X-SPH-Guest")).toBe("1");
      expect(init?.cache).toBe("no-store");
    } finally {
      api.clearToken();
      vi.unstubAllGlobals();
    }
  });
});
