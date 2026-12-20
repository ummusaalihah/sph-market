"use client";
import Link from "next/link";
import { Breakdown, paymentPlan, type Choice } from "@/features/storefront/payment-plan";
import { decimal, kobo, pay, disclosure } from "@/features/storefront/journey";
import { useState, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/api/client";
import { Button } from "@/components/ui/button";
import { StoreContainer, StoreError, StoreLoading } from "@/features/storefront/ui";
import { guest, type Summary, retryKey } from "@/features/storefront/journey";
import { OrderCard } from "@/features/storefront/payment-action";
export default function History() {
  const [tab, set] = useState("all"),
    [offset, page] = useState(0),
    [forgot, clear] = useState(false),
    [error, fail] = useState(false);
  const client = useQueryClient();
  const [selected, select] = useState<Summary[]>([]);
  const [choice, change] = useState<Choice>({});
  const [paying, lock] = useState(false),
    [issue, showIssue] = useState("");
  const retry = useRef({ key: "", signature: "" });
  const parts = selected.map((o) => ({
    key: o.reference,
    name:
      o.items.map((i) => i.product_name + " · " + i.variant_name).join(", ") + " · " + o.reference.slice(-8),
    minimum:
      o.purchase_type === "in_stock"
        ? kobo(o.outstanding_balance)
        : Math.max(1, kobo(o.required_initial_payment) - kobo(o.paid_amount)),
    maximum: kobo(o.outstanding_balance),
  }));
  const plan = paymentPlan(parts, choice, true);
  function toggle(o: Summary) {
    select((prev) =>
      prev.some((v) => v.reference === o.reference)
        ? prev.filter((v) => v.reference !== o.reference)
        : [...prev, o],
    );
    change({});
    showIssue("");
  }
  async function settle() {
    if (paying || !plan.valid || selected.length < 2) return;
    lock(true);
    showIssue("");
    const allocations = selected.map((o) => ({
      order_reference: o.reference,
      amount: plan.shares[o.reference],
    }));
    try {
      const signature = JSON.stringify(allocations);
      if (signature !== retry.current.signature) retry.current = { signature, key: crypto.randomUUID() };
      await pay(
        { order_reference: selected[0].reference },
        decimal(plan.total),
        retry.current.key,
        allocations,
      );
    } catch {
      showIssue(
        "Could not open payment. Check the updated orders for a pending payment before trying again.",
      );
      select([]);
      change({});
      await client.invalidateQueries({ queryKey: ["device-orders"] });
      lock(false);
    }
  }
  const result = useQuery({
    queryKey: ["device-orders", tab, offset],
    queryFn: () => guest<{ items: Summary[]; total: number }>("orders", { tab, offset }),
    enabled: !forgot,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
  });
  async function forget() {
    try {
      await guest("forget");
      sessionStorage.removeItem(retryKey);
      clear(true);
      select([]);
      change({});
      client.removeQueries({ queryKey: ["device-orders"] });
    } catch {
      fail(true);
    }
  }
  return (
    <StoreContainer className="max-w-4xl space-y-5 py-8">
      <h1 className="text-3xl font-black">My Orders</h1>
      <p>
        Orders placed here are visible to anyone using this browser for up to 24 hours. Save your references
        before leaving a shared device.
      </p>
      <Link href="/orders/track" className="block font-bold underline">
        Track an order with a reference and phone number
      </Link>
      {forgot ? (
        <p role="status">Orders forgotten on this device.</p>
      ) : (
        <>
          <div className="flex flex-wrap gap-2">
            {[
              ["all", "All"],
              ["awaiting", "Awaiting payment"],
              ["processing", "Processing"],
              ["completed", "Completed"],
              ["closed", "Closed"],
            ].map(([k, l]) => (
              <button
                className="rounded-lg border border-stone-300 px-3 py-2 text-sm aria-pressed:bg-[var(--primary)] aria-pressed:text-white"
                aria-pressed={k === tab}
                key={k}
                onClick={() => {
                  set(k);
                  page(0);
                }}
              >
                {l}
              </button>
            ))}
          </div>
          {issue && <p role="alert">{issue}</p>}
          {selected.length > 0 && (
            <section className="space-y-3 rounded-xl border bg-stone-50 p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <strong>{selected.length} selected for payment</strong>
                <button
                  disabled={paying}
                  className="underline"
                  onClick={() => {
                    select([]);
                    change({});
                  }}
                >
                  Clear selection
                </button>
              </div>
              {selected.length > 1 ? (
                <>
                  <Breakdown parts={parts} choice={choice} change={change} full disabled={paying} />
                  <p className="text-sm">{disclosure}</p>
                  <Button disabled={!plan.valid || paying} className="w-full" onClick={settle}>
                    {paying ? "Opening payment…" : "Pay selected orders together"}
                  </Button>
                </>
              ) : (
                <p>
                  Select another order for the same customer, or clear your selection to pay individually.
                </p>
              )}
            </section>
          )}
          {result.isPending ? (
            <StoreLoading />
          ) : result.isError && !(result.error instanceof ApiError && result.error.status === 404) ? (
            <StoreError message="Couldn’t load orders." retry={() => void result.refetch()} />
          ) : !result.data?.items.length ? (
            <p>No matching orders on this device.</p>
          ) : (
            <>
              {result.data.items.map((o) => (
                <section key={o.reference + result.dataUpdatedAt} className="space-y-1">
                  {o.can_pay && o.customer_group && result.data.total > 1 && (
                    <label className="flex items-center gap-2 rounded-lg bg-[var(--mint)] p-3 text-sm font-medium">
                      <input
                        type="checkbox"
                        className="size-4"
                        disabled={
                          paying || (!!selected.length && selected[0].customer_group !== o.customer_group)
                        }
                        checked={selected.some((v) => v.reference === o.reference)}
                        onChange={() => toggle(o)}
                      />
                      {selected.length && selected[0].customer_group !== o.customer_group
                        ? "Different customer · pay separately"
                        : "Include in combined payment"}{" "}
                      · {o.reference.slice(-8)}
                    </label>
                  )}
                  <OrderCard initial={o} selecting={selected.length > 0} />
                </section>
              ))}
              {result.data.total > 6 && (
                <div className="flex gap-3">
                  <Button disabled={!offset} onClick={() => page(offset - 6)}>
                    Previous
                  </Button>
                  <Button disabled={offset + 6 >= result.data.total} onClick={() => page(offset + 6)}>
                    Next
                  </Button>
                </div>
              )}
            </>
          )}
          <button className="text-red-800 underline" onClick={forget}>
            Forget orders on this device
          </button>
          {error && <p role="alert">Couldn’t forget orders. Try again.</p>}
        </>
      )}
    </StoreContainer>
  );
}
