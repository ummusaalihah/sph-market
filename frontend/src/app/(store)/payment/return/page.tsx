"use client";
import { useEffect, useState, Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { StoreContainer, MoneyText } from "@/features/storefront/ui";
import { OrderCard, paymentLabel } from "@/features/storefront/payment-action";
import { paymentReturnReference, PAYMENT_RETURN_CONTEXT_KEY } from "@/features/storefront/contracts";
import { guest, type Summary } from "@/features/storefront/journey";
function Return() {
  const params = useSearchParams();
  const ref = paymentReturnReference(new URLSearchParams(params.toString()));
  const [mock, simulate] = useState(process.env.NODE_ENV !== "production" && params.get("mock") === "1"),
    [error, fail] = useState(false),
    [busy, lock] = useState(false);
  useEffect(() => {
    sessionStorage.removeItem(PAYMENT_RETURN_CONTEXT_KEY);
  }, []);
  const result = useQuery({
    queryKey: ["payment-check", ref],
    queryFn: () => guest<Summary>("verify", { payment_reference: ref }),
    enabled: !!ref && !mock,
    retry: false,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    refetchInterval: (q) => {
      const attempt = q.state.data?.attempts.find((a) => a.reference === ref);
      return !q.state.error && attempt?.status === "pending" && !attempt.review && q.state.dataUpdateCount < 4
        ? 2000 * 2 ** (q.state.dataUpdateCount - 1)
        : false;
    },
  });
  const attempt = result.data?.attempts.find((a) => a.reference === ref);
  return (
    <StoreContainer className="max-w-3xl space-y-5 py-8">
      {mock && ref ? (
        <>
          <h1 className="text-2xl font-bold">Local mock payment</h1>
          {["successful", "failed", "pending"].map((outcome) => (
            <Button
              key={outcome}
              disabled={busy}
              onClick={async () => {
                lock(true);
                try {
                  await guest("mock", { payment_reference: ref, outcome });
                  simulate(false);
                } catch {
                  fail(true);
                } finally {
                  lock(false);
                }
              }}
            >
              {outcome}
            </Button>
          ))}
          {error && <p>Mock unavailable.</p>}
        </>
      ) : (
        <>
          <h1 role="status" className="text-3xl font-black">
            {!ref
              ? "Invalid or conflicting payment reference"
              : attempt
                ? paymentLabel(attempt)
                : result.isFetching
                  ? "Checking payment…"
                  : "Payment status unavailable"}
          </h1>
          {result.data?.allocations && attempt?.combined_reference && (
            <section className="space-y-3 rounded-xl border bg-white p-4">
              <h2 className="text-xl font-bold">One payment · {result.data.allocations.length} orders</h2>
              <p>
                Combined amount before fees <MoneyText value={attempt.combined_total} />
              </p>
              {result.data.allocations.map((row) => (
                <div className="flex flex-wrap justify-between gap-2 border-t pt-2" key={row.reference}>
                  <div className="min-w-0">
                    <strong className="capitalize">
                      {row.name === "moq" ? "Group buy" : row.name.replaceAll("_", " ")}
                    </strong>
                    <p className="break-all text-xs">{row.reference}</p>
                  </div>
                  <span>
                    {attempt.receipt ? "Credited" : "Requested"}{" "}
                    <MoneyText value={attempt.receipt ? row.credited : row.amount} />
                  </span>
                </div>
              ))}
              <Link className="block font-semibold underline" href="/my-orders">
                View all orders and receipts
              </Link>
            </section>
          )}
          {result.data && attempt && !result.data.allocations ? (
            <OrderCard key={result.dataUpdatedAt} initial={result.data} returnRef={ref} />
          ) : (
            !result.data?.allocations &&
            !result.isFetching && (
              <p>
                We can’t confirm this payment from this browser. Verification can continue in the background.
                Check your order before paying again.
              </p>
            )
          )}
          {ref && (!attempt || (attempt.status === "pending" && !attempt.review)) && (
            <Button disabled={result.isFetching} onClick={() => void result.refetch()}>
              Check status
            </Button>
          )}
        </>
      )}
      <div className="flex flex-wrap gap-4 font-bold underline">
        <Link href="/my-orders">My Orders & remaining payments</Link>
        <Link href="/orders/track">Track order</Link>
        <Link href="/shop">Continue shopping</Link>
      </div>
    </StoreContainer>
  );
}
export default function Page() {
  return (
    <Suspense fallback={<p>Checking payment…</p>}>
      <Return />
    </Suspense>
  );
}
