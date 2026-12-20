import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api/client";
import type {
  Category,
  Page,
  Product,
  ProductDetail,
  Quote,
  TrackedOrder,
  PaymentInitialization,
  PaymentVerification,
} from "./contracts";

export const publicRequest = <T>(path: string, init?: RequestInit) =>
  api.request<T>(path, init, { auth: false });
export function usePublicQuery<T>(key: readonly unknown[], path: string | null) {
  return useQuery({
    queryKey: ["public", ...key],
    queryFn: ({ signal }) => publicRequest<T>(path!, { signal }),
    enabled: path !== null,
  });
}
export const categories = () => publicRequest<Category[]>("/categories");
export const products = (params: URLSearchParams) => publicRequest<Page<Product>>(`/products?${params}`);
export const product = (slug: string) =>
  publicRequest<ProductDetail>(`/products/${encodeURIComponent(slug)}`);
export const quoteCart = (items: { offer_id: string; quantity: number }[], signal?: AbortSignal) =>
  publicRequest<Quote>("/checkout/quote", {
    signal,
    method: "POST",
    body: JSON.stringify({ items, fulfilment_method: "pickup" }),
  });
export const trackOrder = (reference: string, phone: string) =>
  publicRequest<TrackedOrder>("/orders/track", {
    method: "POST",
    body: JSON.stringify({ reference, phone_number: phone }),
  });
export const initializePayment = (reference: string, phone: string, amount: string, key: string) =>
  publicRequest<PaymentInitialization>("/payments/initialize", {
    method: "POST",
    body: JSON.stringify({ order_reference: reference, phone_number: phone, amount, idempotency_key: key }),
  });
export const verifyPayment = (reference: string, phone: string, paymentReference: string) =>
  publicRequest<PaymentVerification>("/payments/verify", {
    method: "POST",
    body: JSON.stringify({
      order_reference: reference,
      phone_number: phone,
      payment_reference: paymentReference,
    }),
  });
export function publicError(failure: unknown) {
  return failure instanceof ApiError
    ? `${failure.message}${failure.requestId ? ` (request ${failure.requestId})` : ""}`
    : failure instanceof Error
      ? failure.message
      : "Request failed. Please try again.";
}
export function requiresRequote(failure: unknown) {
  return failure instanceof ApiError && failure.status === 409;
}
