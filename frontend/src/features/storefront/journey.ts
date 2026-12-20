import { publicRequest } from "./api";
import type { PaymentInitialization, TrackedOrder } from "./contracts";
export interface Attempt {
  combined_reference?:string|null;
  combined_total?:string|null;
  reference: string;
  status: string;
  review: boolean;
  requested: string;
  credited: string;
  prior?: string | null;
  receipt_method?: string | null;
  masked_customer?: string | null;
  receipt: string | null;
  issued_at: string;
  paid: string;
  buyer_fee?: string | null;
  balance_at_issue: string | null;
  resume_url: string | null;
}
export interface Summary extends TrackedOrder {
  customer_group?:string;
  allocations?:{reference:string;amount:string;credited:string;name:string}[];
  attempts: Attempt[];
  can_pay: boolean;
  collectible: string;
  deadline: string | null;
  timeline: { label: string; at: string }[];
  cash: string;
  transferred_in: string;
  transferred_out: string;
  refunded: string;
  items: (TrackedOrder["items"][number] & { image?: string })[];
}
export interface Proof {
  order_reference?: string;
  phone_number?: string;
}
export const guestInit = (body: unknown) => ({
  method: "POST",
  headers: { "X-SPH-Guest": "1" },
  body: JSON.stringify(body),
});
export const guest = <T>(path: string, body: unknown = {}) =>
  publicRequest<T>("/guest/" + path, guestInit(body));
export const wat = (value: string) =>
  new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
    timeZone: "Africa/Lagos",
  }).format(new Date(value)) + " WAT";
export const kobo = (value: string) => {
  if (!/^\d+(\.\d{1,2})?$/.test(value)) return -1;
  const [n, f = ""] = value.split(".");
  return Number(n) * 100 + Number(f.padEnd(2, "0"));
};
export const decimal = (n: number) => Math.floor(n / 100) + "." + String(n % 100).padStart(2, "0");
export const pickup = process.env.NEXT_PUBLIC_PICKUP_LOCATION;
export const disclosure =
  "Paystack may add a processing fee. Check the final charge before paying. The fee does not reduce your order balance.";
export function checkoutURL(raw: string, ref: string) {
  if (
    process.env.NODE_ENV !== "production" &&
    raw === "mock://checkout/" + ref &&
    ["localhost", "127.0.0.1"].includes(location.hostname)
  )
    return "/payment/return?reference=" + encodeURIComponent(ref) + "&mock=1";
  const url = new URL(raw);
  if (
    url.origin !== "https://checkout.paystack.com" ||
    url.username ||
    url.password ||
    url.protocol !== "https:"
  )
    throw Error("Checkout link unavailable. Check My Orders.");
  return url.href;
}
export async function pay(proof: Proof, amount: string, key: string, allocations?:{order_reference:string;amount:string}[]) {
  const p = await guest<PaymentInitialization>("pay", { ...proof, amount, idempotency_key: key, allocations });
  if (p.status !== "pending" || !p.authorization_url)
    throw Error("Check payment status in My Orders before trying again.");
  location.assign(checkoutURL(p.authorization_url, p.payment_reference));
}
export const buyKey = "sph-buy-now";
export const retryKey = "sph-create-retry";

const bot = process.env.NEXT_PUBLIC_WHATSAPP_BOT_NUMBER;
export const subscribe =
  bot && /^[1-9]\d{7,14}$/.test(bot) ? "https://wa.me/" + bot + "?text=START%20SPH%20UPDATES" : null;
