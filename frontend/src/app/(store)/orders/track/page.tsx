"use client";
import { useState, useSyncExternalStore } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { guest, type Summary } from "@/features/storefront/journey";
import { StoreContainer } from "@/features/storefront/ui";
import { OrderCard } from "@/features/storefront/payment-action";
function subscribe(listener: () => void) {
  window.addEventListener("hashchange", listener);
  return () => window.removeEventListener("hashchange", listener);
}
export default function Track() {
  const token = useSyncExternalStore(
    subscribe,
    () => /^#wa=([\w-]{43})$/.exec(location.hash)?.[1] ?? "",
    () => "",
  );
  const [result, set] = useState<{ order: Summary; phone?: string } | null>(null),
    [busy, lock] = useState(false),
    [error, fail] = useState(false);
  return (
    <StoreContainer className="max-w-3xl space-y-5 py-8">
      <h1 className="text-3xl font-black">Track your order</h1>
      {token && !result && (
        <div className="space-y-3">
          <p>
            Use the browser you checked out with to review payments and receipts. This private link expires
            after ten minutes.
          </p>
          <Button
            disabled={busy}
            onClick={async () => {
              lock(true);
              fail(false);
              try {
                set({ order: await guest<Summary>("whatsapp/order", { token }) });
                history.replaceState(history.state, "", location.pathname);
              } catch {
                fail(true);
              } finally {
                lock(false);
              }
            }}
          >
            Review payments and receipts
          </Button>
          <p>On another device, enter your order details below.</p>
        </div>
      )}
      <form
        className="space-y-4"
        onSubmit={async (e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget),
            phone = String(form.get("phone"));
          lock(true);
          fail(false);
          set(null);
          try {
            set({
              phone,
              order: await guest<Summary>("track", {
                order_reference: String(form.get("reference")).trim(),
                phone_number: phone,
              }),
            });
          } catch {
            fail(true);
          } finally {
            lock(false);
          }
        }}
      >
        <label className="block">
          Order reference
          <Input name="reference" required minLength={32} autoComplete="off" />
        </label>
        <label className="block">
          Phone number used for this order
          <Input name="phone" type="tel" required minLength={8} />
        </label>
        <Button disabled={busy}>Track order</Button>
      </form>
      {error && <p role="alert">Couldn’t retrieve this order. Check both details or try again later.</p>}
      {result && <OrderCard initial={result.order} phone={result.phone} />}
    </StoreContainer>
  );
}
