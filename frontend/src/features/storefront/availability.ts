import { kobo } from "./journey";
import { useQueries } from "@tanstack/react-query";
import { publicRequest } from "./api";
import type { CartLine, ProductDetail } from "./contracts";
export function useAvailability(lines: CartLine[]) {
  const slugs = [...new Set(lines.map((l) => l.productSlug))];
  const details = useQueries({
    queries: slugs.map((slug) => ({
      queryKey: ["public", "product", slug],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        publicRequest<ProductDetail>("/products/" + encodeURIComponent(slug), { signal }),
      retry: false,
      staleTime: 15000,
      refetchInterval: 30000,
    })),
  });
  const blocked = new Map<string, string>();
  for (const l of lines) {
    const result = details[slugs.indexOf(l.productSlug)];
    if (result.isPending) continue;
    const o = result.data?.offers.find((o) => o.id === l.offerId && o.variant_id === l.variantId);
    if (result.isError) blocked.set(l.offerId, "Couldn’t check this item. Reload or choose it again.");
    else if (!o || (o.closes_at && Date.parse(o.closes_at) <= Date.now()))
      blocked.set(l.offerId, "This option is unavailable. Choose another or remove it.");
    else if ((l.groupKey && l.groupKey !== o.group_key) || l.purchaseType !== o.purchase_type)
      blocked.set(l.offerId, "Purchase terms changed. Remove and choose again.");
    else if (kobo(o.selling_price) !== kobo(l.unitPrice) || kobo(o.shipping_fee) !== kobo(l.unitShippingFee))
      blocked.set(l.offerId, "Price or shipping changed. Remove and choose again.");
    else if (l.quantity < o.min_order_quantity || l.quantity > (o.max_order_quantity ?? 10000))
      blocked.set(
        l.offerId,
        "Choose " + o.min_order_quantity + " to " + (o.max_order_quantity ?? 10000) + " units.",
      );
  }
  return {
    offers: new Map(details.flatMap((q) => (q.data?.offers ?? []).map((o) => [o.id, o] as const))),
    checking: details.some((q) => q.isPending),
    blocked,
    eligible: lines.filter((l) => !blocked.has(l.offerId)),
  };
}
