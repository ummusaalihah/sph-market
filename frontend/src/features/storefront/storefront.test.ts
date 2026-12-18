import { describe, expect, it, vi } from "vitest";
import { api, ApiError } from "@/lib/api/client";
import { initializePayment, products, product, quoteCart, requiresRequote, trackOrder, verifyPayment } from "./api";
import { cartAdd, cartQuoteItems, cartRemove, cartUpdate, checkoutKey, estimatedLineTotal, lowestOffer, offersForVariant, parsePaymentReturnContext, paymentReturnReference, paymentState, quoteExpired, selectableGroupKeys, type CartLine, type Offer, type ProductDetail, type Quote } from "./contracts";
const line: CartLine = { offerId: "offer-1", productSlug: "linen-bag", productName: "Linen bag", variantId: "variant-1", variantName: "Green", purchaseType: "in_stock", unitPrice: "100.25", unitShippingFee: "2.50", quantity: 1 };
describe("public storefront contracts", () => {
  it("uses public catalogue endpoints without staff token or refresh", async () => {
    const transport = vi.fn<typeof fetch>(async input => new Response(JSON.stringify(String(input).includes("/products/linen-bag") ? { slug: "linen-bag" } : { items: [], total: 0, limit: 12, offset: 0 })));
    vi.stubGlobal("fetch", transport); api.setToken("staff-token");
    try { await products(new URLSearchParams({ search: "linen", category: "bags", limit: "12" })); await product("linen-bag"); expect(String(transport.mock.calls[0]?.[0])).toContain("/api/v1/products?search=linen&category=bags&limit=12"); expect(String(transport.mock.calls[1]?.[0])).toBe("/api/v1/products/linen-bag"); expect(transport.mock.calls.every(([, init]) => !new Headers(init?.headers).has("Authorization"))).toBe(true); expect(transport.mock.calls).toHaveLength(2); }
    finally { api.clearToken(); vi.unstubAllGlobals(); }
  });
  it("selects offers for the chosen variant and keeps money in cents", () => {
    const detail = { offers: [{ id: "a", variant_id: "v1" }, { id: "b", variant_id: "v2" }] } as ProductDetail;
    expect(offersForVariant(detail, "v2").map(item => item.id)).toEqual(["b"]);
    expect(lowestOffer([{ id: "high", selling_price: "100.00" }, { id: "low", selling_price: "99.50" }] as Offer[])?.id).toBe("low");
    expect(estimatedLineTotal({ ...line, quantity: 3 })).toBe("308.25");
  });
  it("persists logical cart operations and sends only offer IDs and quantities for grouping", () => {
    const added = cartAdd([], line); expect(cartAdd(added, line)[0].quantity).toBe(2);
    expect(cartUpdate(added, line.offerId, 4)[0].quantity).toBe(4);
    expect(cartUpdate(added, line.offerId, 0)).toEqual(added);
    expect(cartQuoteItems(added)).toEqual([{ offer_id: "offer-1", quantity: 1 }]);
    expect(cartRemove(added, line.offerId)).toEqual([]);
    const quote = { groups: [{ key: "in_stock" }, { key: "preorder:batch" }] } as Quote;
    expect(selectableGroupKeys(quote)).toEqual(["in_stock", "preorder:batch"]);
  });
  it("expires quotes and reuses an idempotency key only for identical submissions", () => {
    expect(quoteExpired("2026-01-01T00:00:00Z", Date.parse("2026-01-02T00:00:00Z"))).toBe(true);
    expect(quoteExpired("2026-01-03T00:00:00Z", Date.parse("2026-01-02T00:00:00Z"))).toBe(false);
    const create = vi.fn().mockReturnValueOnce("key-1").mockReturnValueOnce("key-2");
    const first = checkoutKey(null, { groups: ["a"] }, create);
    expect(checkoutKey(first, { groups: ["a"] }, create).key).toBe("key-1");
    expect(checkoutKey(first, { groups: ["b"] }, create).key).toBe("key-2");
    expect(create).toHaveBeenCalledTimes(2);
    expect(requiresRequote(new ApiError(409, "CONFLICT", "Price changed"))).toBe(true);
    expect(requiresRequote(new ApiError(503, "UNAVAILABLE", "Provider down"))).toBe(false);
  });
  it("quotes, tracks, and verifies through guest endpoints without staff auth", async () => {
    const transport = vi.fn<typeof fetch>(async (input, init) => new Response(JSON.stringify({ path: String(input), body: JSON.parse(String(init?.body)) })));
    vi.stubGlobal("fetch", transport); api.setToken("staff-token");
    try { expect((await quoteCart([{ offer_id: "offer-1", quantity: 2 }]) as unknown as { body: { fulfilment_method: string } }).body.fulfilment_method).toBe("pickup"); await trackOrder("R".repeat(32), "08012345678"); await initializePayment("R".repeat(32), "08012345678", "100.00", "key-12345678"); await verifyPayment("R".repeat(32), "08012345678", "PAY-12345678"); expect(transport.mock.calls.map(([path]) => String(path))).toEqual(["/api/v1/checkout/quote", "/api/v1/orders/track", "/api/v1/payments/initialize", "/api/v1/payments/verify"]); expect(transport.mock.calls.every(([, init]) => !new Headers(init?.headers).has("Authorization"))).toBe(true); }
    finally { api.clearToken(); vi.unstubAllGlobals(); }
  });
  it("treats only provider verified payments without review as successful", () => {
    const result = { payment_status: "successful", requires_review: false } as Parameters<typeof paymentState>[0];
    expect(paymentState(result)).toBe("verified"); expect(paymentState({ ...result, requires_review: true })).toBe("review"); expect(paymentState({ ...result, payment_status: "pending" })).toBe("pending"); expect(paymentState({ ...result, payment_status: "failed" })).toBe("failed");
    expect(paymentReturnReference(new URLSearchParams("trxref=PAY-123"))).toBe("PAY-123");
    const context = JSON.stringify({ orderReference: "R".repeat(32), phone: "+2348012345678", paymentReference: "PAY-123" });
    expect(parsePaymentReturnContext(context, "PAY-123")).toEqual({ orderReference: "R".repeat(32), phone: "+2348012345678", paymentReference: "PAY-123" });
    expect(parsePaymentReturnContext(context, "PAY-OTHER")).toBeNull();
  });
});
