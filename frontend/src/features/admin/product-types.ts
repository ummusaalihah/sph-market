export interface Product {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  category_id: string | null;
  is_active: boolean;
  variants: Variant[];
  images: ImageRef[];
}
export interface Category {
  id: string;
  name: string;
  slug: string;
  is_active: boolean;
}
export interface Variant {
  id: string;
  name: string;
  sku: string;
  attributes: Record<string, string>;
  stock_quantity?: number;
  is_active: boolean;
}
export interface ImageRef {
  id: string;
  image_url: string;
  variant_id: string | null;
  alt_text: string | null;
  sort_order: number;
}
export interface Batch {
  opens_at?: string | null;
  id: string;
  name: string;
  reference: string;
  status: string;
  closes_at: string;
  shipping_method: string;
  estimated_arrival_at: string | null;
}
export interface Campaign {
  id: string;
  name: string;
  batch_id: string;
  status: string;
  min_quantity: number;
  qualification_mode: string;
}
export interface Offer {
  activation_issue?: string | null;
  last_proposal_rejected?: boolean;
  id: string;
  variant_id: string;
  purchase_type: "in_stock" | "preorder" | "moq";
  batch_id: string | null;
  moq_campaign_id: string | null;
  min_order_quantity: number;
  selling_price: string;
  shipping_fee: string;
  is_active: boolean;
  pending_price?: string | null;
  pricing_mode?: string;
  supplier_price?: string | null;
  supplier_currency?: string | null;
  estimated_expenses?: string;
  markup_percentage?: string | null;
  pending_pricing_snapshot?: { fingerprint: string } | null;
}
export interface Readiness {
  ready: boolean;
  issues: string[];
  eligible_offer_count: number;
  offer_count: number;
  priced_count: number;
  pending_count: number;
}

export const labels: Record<string, string> = {
  in_stock: "In stock",
  preorder: "Preorder",
  pooled: "Group purchase",
  single_buyer: "Individual bulk purchase",
  moq: "Minimum quantity purchase",
};
export const hasPrice = (price: string) => /[1-9]/.test(price);
export const selectStyle = "w-full min-w-0 rounded-lg border border-line bg-white p-2.5";
