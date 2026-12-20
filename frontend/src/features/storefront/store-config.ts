import { usePublicQuery } from "./api";
export type Policy = "terms" | "refunds" | "privacy";
export type StoreConfig = {
  whatsapp_number: string | null;
  whatsapp_bot_number: string | null;
  support_email: string;
  palette: Record<string, string>;
  checkout_enabled: boolean;
  documents: Record<
    Policy,
    { sections: [string, string][]; effective: string | null; published: boolean; version: string }
  >;
};
export function useStoreConfig() {
  return usePublicQuery<StoreConfig>(["store-config"], "/store/config");
}

function whatsappUrl(number?: string | null) {
  return number && /^[1-9]\d{7,14}$/.test(number) ? "https://wa.me/" + number : null;
}

export function botUrl(config?: StoreConfig) {
  return whatsappUrl(config?.whatsapp_bot_number);
}

export function requestUrl(config?: StoreConfig, context = "") {
  const owner = whatsappUrl(config?.whatsapp_number);
  if (!owner) return null;
  const text =
    "Hello SPH Market, I’d like help sourcing a product.\nProduct or link: " +
    context +
    "\nQuantity: \nPreferred colour or size: \nBudget: \nRequired date: \nI can send a reference photo here.";
  return owner + "?text=" + encodeURIComponent(text);
}
