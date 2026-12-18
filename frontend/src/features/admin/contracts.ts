import { z } from "zod";

export const productSchema = z.object({ name: z.string().trim().min(1), slug: z.string().regex(/^[a-z0-9]+(?:-[a-z0-9]+)*$/), category_id: z.string(), description: z.string() });
export const adjustmentSchema = z.object({ quantity_change: z.number().int().refine(value => value !== 0), reason: z.string().trim().min(1) });

export function suggestSlug(name: string): string {
  return name.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
}

export function stockAdjustmentRequest(variantId: string, quantityChange: number, reason: string, idempotencyKey: string) {
  const body = adjustmentSchema.parse({ quantity_change: quantityChange, reason });
  return { path: `/admin/inventory/${variantId}/adjustments`, method: "POST" as const, headers: { "Idempotency-Key": idempotencyKey }, body };
}

export function priceApprovalRequest(offerId: string, fingerprint: string) {
  if (!/^[a-f0-9]{64}$/.test(fingerprint)) throw new Error("Invalid pricing fingerprint");
  return { path: `/admin/offers/${offerId}/pricing/approve`, method: "POST" as const, body: { expected_fingerprint: fingerprint } };
}

export function canOfferCompletion(status: string) { return status === "ready"; }
export function canRequestRefund(status: string, kind: "cancellation" | "moq_failure") {
  return kind === "cancellation" ? status === "cancelled" : status === "awaiting_moq_resolution";
}

export function canCompleteRollover(status: string) { return status === "accepted"; }
export function rolloverAcceptance(reference: string, phone: string, proposal: { status: string; proposal_fingerprint: string }) {
  if (proposal.status !== "pending" || !/^[a-f0-9]{64}$/i.test(proposal.proposal_fingerprint)) throw new Error("Proposal must be pending with a valid fingerprint");
  return { source_reference: reference, phone_number: phone, proposal_fingerprint: proposal.proposal_fingerprint };
}
