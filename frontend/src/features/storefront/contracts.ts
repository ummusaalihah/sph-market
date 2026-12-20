export interface Category {
  product_count: number;
  featured: boolean;
  parent_id: string | null;
  image_url: string | null;
  seo_title?: string | null;
  seo_description?: string | null;
  id: string;
  slug: string;
  name: string;
  description: string | null;
}
export interface Product {
  id: string;
  slug: string;
  name: string;
  description: string | null;
  category_id: string | null;
}
export interface Variant {
  id: string;
  name: string;
  sku: string;
  attributes: Record<string, string>;
}
export interface Offer {
  group_key?: string;
  deposit_percentage?: string | null;
  max_order_quantity?: number;
  progress?: { threshold_met: boolean; qualified_quantity?: number } | null;
  id: string;
  variant_id: string;
  purchase_type: "in_stock" | "preorder" | "moq";
  selling_price: string;
  shipping_fee: string;
  min_order_quantity: number;
  batch_id: string | null;
  moq_campaign_id: string | null;
  batch_name?: string | null;
  closes_at?: string | null;
  estimated_arrival_at?: string | null;
  shipping_method?: string | null;
  moq_min_quantity?: number | null;
  moq_qualification_mode?: "pooled" | "single_buyer" | null;
}
export interface ProductImage {
  id: string;
  variant_id: string | null;
  image_url: string;
  alt_text: string | null;
  sort_order: number;
}
export interface ProductDetail extends Product {
  variants: Variant[];
  images: ProductImage[];
  offers: Offer[];
}
export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}
export interface CartLine {
  groupKey?: string;
  offerId: string;
  productSlug: string;
  productName: string;
  variantId: string;
  variantName: string;
  purchaseType: Offer["purchase_type"];
  unitPrice: string;
  unitShippingFee: string;
  quantity: number;
  imageUrl?: string;
}
export interface QuoteItem {
  offer_id: string;
  variant_id: string;
  product_name: string;
  variant_name: string;
  quantity: number;
  unit_price: string;
  unit_shipping_fee: string;
  sku: string;
}
export interface QuoteGroup {
  batch_name?: string | null;
  closes_at?: string | null;
  key: string;
  purchase_type: Offer["purchase_type"];
  batch_id: string | null;
  moq_campaign_id: string | null;
  shipping_method: string | null;
  estimated_arrival_at: string | null;
  fulfilment_method: "pickup" | "delivery";
  items: QuoteItem[];
  subtotal: string;
  shipping_total: string;
  total_amount: string;
  required_initial_payment: string;
  deposit_percentage: string;
  refund_percentage: string;
}
export interface Quote {
  groups: QuoteGroup[];
  expires_at: string;
  quote_token: string;
}
export interface CreatedOrder {
  group_key?: string;
  id: string;
  reference: string;
  status: string;
  purchase_type: string;
  total_amount: string;
  required_initial_payment: string;
  currency: string;
  quote_expires_at: string;
}
export interface CreatedOrders {
  orders: CreatedOrder[];
}
export interface TrackedOrder {
  reference: string;
  status: string;
  purchase_type: string;
  batch: { reference: string; shipping_method: string; estimated_arrival_at: string | null } | null;
  fulfilment_method: string;
  currency: string;
  subtotal: string;
  shipping_total: string;
  total_amount: string;
  required_initial_payment: string;
  paid_amount: string;
  outstanding_balance: string;
  rollover_available: boolean;
  items: {
    product_name: string;
    variant_name: string;
    variant_attributes: Record<string, string>;
    sku: string;
    quantity: number;
    unit_price: string;
    unit_shipping_fee: string;
  }[];
}
export interface PaymentInitialization {
  payment_reference: string;
  amount: string;
  currency: string;
  status: string;
  authorization_url: string;
}
export interface PaymentVerification {
  payment_reference: string;
  payment_status: string;
  requires_review: boolean;
  status: string;
  paid_amount: string;
  outstanding_balance: string;
  currency: string;
}

export function cartAdd(lines: CartLine[], incoming: CartLine): CartLine[] {
  const existing = lines.find((line) => line.offerId === incoming.offerId);
  if (
    existing &&
    (existing.variantId !== incoming.variantId ||
      (existing.groupKey && incoming.groupKey && existing.groupKey !== incoming.groupKey))
  )
    return lines;
  return existing
    ? lines.map((line) =>
        line.offerId === incoming.offerId
          ? { ...line, quantity: Math.min(10000, line.quantity + incoming.quantity) }
          : line,
      )
    : [...lines, incoming];
}
export function cartUpdate(lines: CartLine[], offerId: string, quantity: number): CartLine[] {
  if (!Number.isInteger(quantity) || quantity < 1 || quantity > 10000) return lines;
  return lines.map((line) => (line.offerId === offerId ? { ...line, quantity } : line));
}
export function cartRemove(lines: CartLine[], offerId: string): CartLine[] {
  return lines.filter((line) => line.offerId !== offerId);
}
export function cartQuoteItems(lines: CartLine[]) {
  return lines.map((line) => ({ offer_id: line.offerId, quantity: line.quantity }));
}
export function quoteExpired(expiresAt: string, now = Date.now()) {
  return !Number.isFinite(Date.parse(expiresAt)) || Date.parse(expiresAt) <= now;
}
export function selectableGroupKeys(quote: Quote) {
  return quote.groups.map((group) => group.key);
}
export function offersForVariant(detail: ProductDetail, variantId: string | undefined) {
  return variantId ? detail.offers.filter((offer) => offer.variant_id === variantId) : [];
}
export function imagesForVariant(detail: ProductDetail, variantId: string | undefined) {
  return detail.images
    .filter((image) => image.variant_id === null || image.variant_id === variantId)
    .sort(
      (a, b) =>
        Number(b.variant_id === variantId) - Number(a.variant_id === variantId) ||
        a.sort_order - b.sort_order,
    );
}
export function lowestOffer(offers: Offer[]) {
  const cents = (value: string) => {
    const [whole, fraction = ""] = value.split(".");
    return BigInt(whole) * BigInt(100) + BigInt(fraction.padEnd(2, "0"));
  };
  return offers.reduce<Offer | undefined>(
    (lowest, offer) => (!lowest || cents(offer.selling_price) < cents(lowest.selling_price) ? offer : lowest),
    undefined,
  );
}
export function checkoutKey(
  previous: { fingerprint: string; key: string } | null,
  payload: unknown,
  create: () => string,
) {
  const fingerprint = JSON.stringify(payload);
  return previous?.fingerprint === fingerprint ? previous : { fingerprint, key: create() };
}
export function paymentState(result: PaymentVerification): "verified" | "review" | "failed" | "pending" {
  if (result.requires_review) return "review";
  if (result.payment_status === "successful") return "verified";
  if (["failed", "abandoned"].includes(result.payment_status)) return "failed";
  return "pending";
}
export function estimatedLineTotal(line: CartLine): string {
  const cents = (value: string) => {
    const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(value);
    return match ? BigInt(match[1]) * BigInt(100) + BigInt((match[2] ?? "").padEnd(2, "0")) : BigInt(0);
  };
  const amount = (cents(line.unitPrice) + cents(line.unitShippingFee)) * BigInt(line.quantity);
  return `${amount / BigInt(100)}.${String(amount % BigInt(100)).padStart(2, "0")}`;
}
export function estimatedCartTotal(lines: CartLine[]): string {
  const cents = lines.reduce((sum, line) => {
    const [whole, fraction = ""] = estimatedLineTotal(line).split(".");
    return sum + BigInt(whole) * BigInt(100) + BigInt(fraction);
  }, BigInt(0));
  return `${cents / BigInt(100)}.${String(cents % BigInt(100)).padStart(2, "0")}`;
}
export function paymentReturnReference(params: URLSearchParams) {
  const values = [...params.getAll("reference"), ...params.getAll("trxref")];
  return values.length && new Set(values).size === 1 && /^[a-z0-9._-]{1,100}$/i.test(values[0])
    ? values[0]
    : "";
}
export const PAYMENT_RETURN_CONTEXT_KEY = "sph-market-payment-return";
export interface PaymentReturnContext {
  orderReference: string;
  phone: string;
  paymentReference: string;
}
export function parsePaymentReturnContext(
  value: string | null,
  expectedPaymentReference: string,
): PaymentReturnContext | null {
  if (!value) return null;
  try {
    const context: unknown = JSON.parse(value);
    if (!context || typeof context !== "object") return null;
    const candidate = context as Partial<PaymentReturnContext>;
    if (typeof candidate.orderReference !== "string" || candidate.orderReference.length !== 32) return null;
    if (typeof candidate.phone !== "string" || candidate.phone.length < 8 || candidate.phone.length > 32)
      return null;
    if (candidate.paymentReference !== expectedPaymentReference) return null;
    return {
      orderReference: candidate.orderReference,
      phone: candidate.phone,
      paymentReference: expectedPaymentReference,
    };
  } catch {
    return null;
  }
}
