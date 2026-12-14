"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { cartAdd, cartRemove, cartUpdate, type CartLine } from "./contracts";
const KEY = "smh-cart-v1";
interface CartValue { lines: CartLine[]; ready: boolean; add: (line: CartLine) => void; update: (offerId: string, quantity: number) => void; remove: (offerId: string) => void; removeMany: (offerIds: string[]) => void; clear: () => void }
const Context = createContext<CartValue | null>(null);
export function CartProvider({ children }: { children: React.ReactNode }) {
  const [lines, setLines] = useState<CartLine[]>([]); const [ready, setReady] = useState(false);
  useEffect(() => { try { const value: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]"); if (Array.isArray(value)) setLines(value.filter((item): item is CartLine => typeof item === "object" && item !== null && typeof item.offerId === "string" && typeof item.productSlug === "string" && Number.isInteger(item.quantity) && item.quantity > 0 && item.quantity <= 10000)); } catch { /* ignore malformed local cart */ } setReady(true); }, []);
  useEffect(() => { if (ready) localStorage.setItem(KEY, JSON.stringify(lines)); }, [lines, ready]);
  return <Context.Provider value={{ lines, ready, add: line => setLines(current => cartAdd(current, line)), update: (id, quantity) => setLines(current => cartUpdate(current, id, quantity)), remove: id => setLines(current => cartRemove(current, id)), removeMany: ids => setLines(current => current.filter(line => !ids.includes(line.offerId))), clear: () => setLines([]) }}>{children}</Context.Provider>;
}
export function useCart() { const value = useContext(Context); if (!value) throw new Error("CartProvider is required"); return value; }
