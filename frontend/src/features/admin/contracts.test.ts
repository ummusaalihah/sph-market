import { describe, expect, it } from "vitest";
import { adjustmentSchema, canOfferCompletion, priceApprovalRequest, productSchema, stockAdjustmentRequest } from "./contracts";

describe("admin request contracts", () => {
  it("validates product slugs before a write", () => {
    expect(productSchema.safeParse({ name: "Bag", slug: "bag-1", category_id: "", description: "" }).success).toBe(true);
    expect(productSchema.safeParse({ name: "Bag", slug: "Bag 1", category_id: "", description: "" }).success).toBe(false);
  });

  it("rejects zero or fractional stock adjustments and keeps the idempotency key", () => {
    expect(adjustmentSchema.safeParse({ quantity_change: 0, reason: "Count" }).success).toBe(false);
    expect(adjustmentSchema.safeParse({ quantity_change: 1.5, reason: "Count" }).success).toBe(false);
    expect(stockAdjustmentRequest("variant-id", -2, "Count correction", "same-key")).toEqual({ path: "/admin/inventory/variant-id/adjustments", method: "POST", headers: { "Idempotency-Key": "same-key" }, body: { quantity_change: -2, reason: "Count correction" } });
  });

  it("approves only a backend fingerprint and exposes completion only for READY", () => {
    const fingerprint = "a".repeat(64);
    expect(priceApprovalRequest("offer-id", fingerprint)).toEqual({ path: "/admin/offers/offer-id/pricing/approve", method: "POST", body: { expected_fingerprint: fingerprint } });
    expect(() => priceApprovalRequest("offer-id", "bad")).toThrow("Invalid pricing fingerprint");
    expect(canOfferCompletion("ready")).toBe(true);
    expect(canOfferCompletion("confirmed")).toBe(false);
  });
});
