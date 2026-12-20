"use client";
import Link from "next/link";
import { useCart } from "@/features/storefront/cart-context";
import { useAvailability } from "@/features/storefront/availability";
import { estimatedLineTotal, estimatedCartTotal } from "@/features/storefront/contracts";
import { StoreContainer, Photo, MoneyText, StoreEmpty, offerLabel } from "@/features/storefront/ui";
import { Button } from "@/components/ui/button";
export default function Cart() {
  const { lines, ready, update, remove } = useCart();
  const { eligible, blocked } = useAvailability(lines);
  return (
    <StoreContainer className="py-8">
      <h1 className="mb-6 text-3xl font-black">Your cart</h1>
      {!ready ? (
        <p role="status">Loading cart…</p>
      ) : !lines.length ? (
        <StoreEmpty
          title="Your cart is waiting"
          text="Find something you love."
          href="/shop"
          action="Explore products"
        />
      ) : (
        <div className="grid gap-5 lg:grid-cols-[1fr_340px]">
          <div className="space-y-3">
            {lines.map((l) => (
              <article key={l.offerId} className="flex gap-4 rounded-xl border border-stone-200 bg-white p-4">
                <Photo
                  src={l.imageUrl}
                  alt={l.productName}
                  className="size-20 shrink-0 rounded-lg sm:size-32"
                />
                <div className="flex-1 space-y-2">
                  <Link
                    className="font-bold underline"
                    href={"/shop/" + l.productSlug + "?offer=" + l.offerId}
                  >
                    {l.productName} · {l.variantName}
                  </Link>
                  <p className="text-sm">
                    {offerLabel(l.purchaseType)} · <MoneyText value={l.unitPrice} /> each{" "}
                    {Number(l.unitShippingFee) > 0 && (
                      <>
                        + <MoneyText value={l.unitShippingFee} /> shipping each
                      </>
                    )}
                  </p>
                  <div className="flex flex-wrap items-center gap-3">
                    <label>
                      Qty{" "}
                      <input
                        type="number"
                        className="w-20 rounded border p-2"
                        min={1}
                        max={10000}
                        value={l.quantity}
                        onChange={(e) => update(l.offerId, Number(e.target.value))}
                      />
                    </label>
                    <button className="text-sm underline" onClick={() => remove(l.offerId)}>
                      Remove
                    </button>
                    <strong className="ml-auto">
                      <MoneyText value={estimatedLineTotal(l)} />
                    </strong>
                  </div>
                  {blocked.has(l.offerId) && (
                    <p role="alert" className="text-red-800">
                      {blocked.get(l.offerId)}
                    </p>
                  )}
                </div>
              </article>
            ))}
          </div>
          <aside className="h-fit space-y-4 rounded-xl bg-[var(--mint)] p-5">
            <h2 className="text-xl font-bold">
              Estimated total · <MoneyText value={estimatedCartTotal(eligible)} />
            </h2>
            <p>Pickup only. We’ll confirm current prices and availability at checkout.</p>
            {blocked.size > 0 && <p>Unavailable items stay in your cart.</p>}
            {!!eligible.length && (
              <Button className="w-full" asChild>
                <Link href="/checkout">Continue to checkout →</Link>
              </Button>
            )}
          </aside>
        </div>
      )}
    </StoreContainer>
  );
}
