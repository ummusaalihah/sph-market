"use client";
import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PAYMENT_RETURN_CONTEXT_KEY, parsePaymentReturnContext, paymentReturnReference, paymentState, type PaymentVerification } from "@/features/storefront/contracts";
import { publicError, verifyPayment } from "@/features/storefront/api";
import { MoneyText, StoreContainer } from "@/features/storefront/ui";
function ReturnContent() {
  const params = useSearchParams(); const [reference, setReference] = useState(params.get("order") ?? ""), [phone, setPhone] = useState(""), [paymentRef, setPaymentRef] = useState(paymentReturnReference(params)), [pending, setPending] = useState(false), [result, setResult] = useState<PaymentVerification | null>(null), [error, setError] = useState<string | null>(null);
  const returnReference = paymentReturnReference(params); const autoVerificationAttempted = useRef<string | null>(null);
  const verifyMutation = useMutation({ mutationFn: ({ reference, phone, paymentRef }: { reference: string; phone: string; paymentRef: string }) => verifyPayment(reference, phone, paymentRef) });
  useEffect(() => {
    if (!returnReference || autoVerificationAttempted.current === returnReference) return;
    const context = parsePaymentReturnContext(sessionStorage.getItem(PAYMENT_RETURN_CONTEXT_KEY), returnReference);
    if (!context) return;
    autoVerificationAttempted.current = returnReference;
    setReference(context.orderReference); setPhone(context.phone); setPaymentRef(context.paymentReference); setPending(true); setError(null);
    void verifyPayment(context.orderReference, context.phone, context.paymentReference).then(value => {
      setResult(value);
      sessionStorage.removeItem(PAYMENT_RETURN_CONTEXT_KEY);
    }).catch(failure => setError(publicError(failure))).finally(() => setPending(false));
  }, [returnReference]);
  async function check(event: React.FormEvent) { event.preventDefault(); if (pending) return; setPending(true); setError(null); setResult(null); try { setResult(await verifyMutation.mutateAsync({ reference: reference.trim(), phone: phone.trim(), paymentRef: paymentRef.trim() })); } catch (failure) { setError(publicError(failure)); } finally { setPending(false); } }
  const confirmed = result && paymentState(result) === "verified"; const failed = result && paymentState(result) === "failed";
  return <StoreContainer className="max-w-2xl py-12"><h1 className="text-3xl font-black">Check payment</h1><p className="mt-3 text-sm text-[#62706d]">A provider redirect is not a payment receipt. We ask the backend to verify the payment and apply it to your order.</p><form className="mt-7 space-y-4 rounded-2xl border border-[#e8e4da] bg-white p-5" onSubmit={event => void check(event)}><label className="block text-sm">Order reference<Input className="mt-1" required minLength={32} maxLength={32} value={reference} onChange={e => setReference(e.target.value)} /></label><label className="block text-sm">Order phone number<Input className="mt-1" required minLength={8} maxLength={32} type="tel" value={phone} onChange={e => setPhone(e.target.value)} /></label><label className="block text-sm">Payment reference<Input className="mt-1" required minLength={8} value={paymentRef} onChange={e => setPaymentRef(e.target.value)} /></label><Button disabled={pending}>{pending ? "Verifying…" : "Verify with provider"}</Button></form>{error && <div role="alert" className="mt-5 rounded-xl bg-rose-50 p-4 text-sm text-rose-800">{error}</div>}{result && <div role="status" className={`mt-5 rounded-2xl border p-5 ${confirmed ? "border-emerald-200 bg-emerald-50" : failed ? "border-rose-200 bg-rose-50" : "border-amber-200 bg-amber-50"}`}><h2 className="text-xl font-bold">{confirmed ? "Payment verified" : result.requires_review ? "Payment needs review" : failed ? "Payment failed" : "Payment still pending"}</h2><p className="mt-2 text-sm">Provider status: {result.payment_status}. Order status: {result.status.replaceAll("_", " ")}.</p>{confirmed && <p className="mt-2 text-sm">Applied to order: <MoneyText value={result.paid_amount} /> · remaining: <MoneyText value={result.outstanding_balance} /></p>}{result.requires_review && <p className="mt-2 text-sm">The provider result needs staff reconciliation. Do not start another payment until this attempt is resolved.</p>}{!confirmed && !failed && !result.requires_review && <p className="mt-2 text-sm">A pending result does not confirm payment. Check again later with this reference.</p>}</div>}<Link href="/orders/track" className="mt-6 inline-block text-sm font-semibold text-[#176b62] underline">Track your order</Link></StoreContainer>;
}
export default function PaymentReturnPage() { return <Suspense fallback={<StoreContainer className="py-10 sm:py-14">Loading…</StoreContainer>}><ReturnContent /></Suspense>; }
