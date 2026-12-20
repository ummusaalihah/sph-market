"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { cartAdd, cartRemove, cartUpdate, type CartLine } from "./contracts";
const KEY = "sph-cart-v1";
interface CartValue {
  lines: CartLine[];
  ready: boolean;
  add: (line: CartLine) => void;
  update: (offerId: string, quantity: number) => void;
  remove: (offerId: string) => void;
  removeMany: (offerIds: string[]) => void;
  clear: () => void;
}
const Context = createContext<CartValue | null>(null);
export function CartProvider({ children }: { children: React.ReactNode }) {
  const [lines, setLines] = useState<CartLine[]>([]);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    try {
      const value: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
      if (Array.isArray(value))
        setLines(
          value.filter(
            (item): item is CartLine =>
              typeof item === "object" &&
              item !== null &&
              typeof item.offerId === "string" &&
              typeof item.productSlug === "string" &&
              /^[a-z0-9-]{1,250}$/.test(item.productSlug) &&
              typeof item.productName === "string" &&
              typeof item.variantName === "string" &&
              ["preorder", "moq", "in_stock"].includes(item.purchaseType) &&
              typeof item.variantId === "string" &&
              typeof item.unitPrice === "string" &&
              typeof item.unitShippingFee === "string" &&
              /^\d{1,12}(\.\d{1,2})?$/.test(item.unitPrice) &&
              /^\d{1,12}(\.\d{1,2})?$/.test(item.unitShippingFee) &&
              Number.isInteger(item.quantity) &&
              item.quantity > 0 &&
              item.quantity <= 10000,
          ),
        );
    } catch {
      /* ignore malformed local cart */
    }
    setReady(true);
  }, []);
  useEffect(() => {
    if (ready)
      try {
        localStorage.setItem(KEY, JSON.stringify(lines));
      } catch {
        /* Session-only when storage is unavailable. */
      }
  }, [lines, ready]);
  return (
    <Context.Provider
      value={{
        lines,
        ready,
        add: (line) => setLines((current) => cartAdd(current, line)),
        update: (id, quantity) => setLines((current) => cartUpdate(current, id, quantity)),
        remove: (id) => setLines((current) => cartRemove(current, id)),
        removeMany: (ids) => setLines((current) => current.filter((line) => !ids.includes(line.offerId))),
        clear: () => setLines([]),
      }}
    >
      {children}
    </Context.Provider>
  );
}
export function useCart() {
  const value = useContext(Context);
  if (!value) throw new Error("CartProvider is required");
  return value;
}

export function useOptionalCart() {
  return useContext(Context);
}
