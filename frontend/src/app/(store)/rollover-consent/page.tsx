"use client";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api/client";
import { rolloverAcceptance } from "@/features/admin/contracts";
import { MoneyText, StoreContainer } from "@/features/storefront/ui";

interface FinancialSnapshot {
  original_order_value: string;
  proposed_order_value: string;
  eligible_transferred_payment: string;
  outstanding_balance: string;
  excess_refundable_amount: string;
  currency: string;
  pricing_revision: string;
  expires_at: string;
}
interface GuestProposal {
  id: string;
  status: string;
  offered_terms_snapshot: {
    items?: { product_name: string; variant_name: string; quantity: number }[];
    shipping_method?: string | null;
    estimated_arrival_at?: string | null;
  };
  financial_snapshot: FinancialSnapshot | null;
  proposal_fingerprint: string;
  expires_at: string;
}
export default function RolloverConsentPage() {
  const [reference, setReference] = useState(""),
    [phone, setPhone] = useState(""),
    [proposal, setProposal] = useState<GuestProposal | null>(null),
    [consent, setConsent] = useState(false),
    [pending, setPending] = useState(false),
    [error, setError] = useState<string | null>(null);
  async function lookup(event: React.FormEvent) {
    event.preventDefault();
    setPending(true);
    setError(null);
    setProposal(null);
    setConsent(false);
    try {
      const value = await api.request<GuestProposal>(
        "/rollovers/lookup",
        { method: "POST", body: JSON.stringify({ source_reference: reference, phone_number: phone }) },
        { auth: false },
      );
      setProposal(value);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not look up proposal.");
    } finally {
      setPending(false);
    }
  }
  async function decide(choice: "accept" | "decline") {
    if (!proposal || (choice === "accept" && (!consent || !proposal.financial_snapshot))) return;
    setPending(true);
    setError(null);
    try {
      const current = proposal;
      const payload =
        choice === "accept"
          ? rolloverAcceptance(reference, phone, current)
          : { source_reference: reference, phone_number: phone };
      const value = await api.request<GuestProposal>(
        `/rollovers/${current.id}/${choice}`,
        { method: "POST", body: JSON.stringify(payload) },
        { auth: false },
      );
      setProposal(value);
      setConsent(false);
    } catch (failure) {
      setProposal(null);
      setConsent(false);
      setError(
        failure instanceof ApiError
          ? `${failure.message}. Look up the proposal again before deciding.`
          : "Proposal changed or could not be processed. Look it up again.",
      );
    } finally {
      setPending(false);
    }
  }
  const terms = proposal?.financial_snapshot;
  return (
    <StoreContainer className="max-w-3xl py-8 sm:py-12">
      <p className="text-xs font-bold uppercase tracking-widest text-[var(--hover)]">Order resolution</p>
      <h1 className="mt-1 text-3xl font-black">Review your options</h1>
      <p className="mt-3 text-sm text-[var(--muted)]">
        If a group purchase did not qualify, you may be offered a replacement in the next batch. Verify your
        original order to see the proposal.
      </p>
      <form
        className="mt-6 grid gap-3 rounded-xl border border-[var(--border)] bg-white p-5 sm:grid-cols-2"
        onSubmit={(event) => void lookup(event)}
      >
        <label className="text-sm">
          Original order reference
          <Input
            className="mt-1"
            required
            minLength={32}
            maxLength={32}
            value={reference}
            onChange={(e) => {
              setReference(e.target.value);
              setProposal(null);
            }}
          />
        </label>
        <label className="text-sm">
          Order phone number
          <Input
            className="mt-1"
            required
            minLength={8}
            type="tel"
            value={phone}
            onChange={(e) => {
              setPhone(e.target.value);
              setProposal(null);
            }}
          />
        </label>
        <Button className="sm:col-span-2" disabled={pending}>
          {pending ? "Looking up…" : "Find my options"}
        </Button>
      </form>
      {error && (
        <p role="alert" className="mt-4 rounded-xl bg-rose-50 p-4 text-sm text-rose-800">
          {error}
        </p>
      )}
      {proposal && (
        <section className="mt-6 space-y-5 rounded-xl border border-[var(--border)] bg-white p-5">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-[var(--hover)]">
              Join the next batch
            </p>
            <h2 className="mt-1 text-xl font-bold">Transfer your existing payment</h2>
            <p className="mt-1 text-sm capitalize text-[var(--muted)]">Proposal {proposal.status}</p>
          </div>
          {terms ? (
            <>
              <dl className="grid gap-3 text-sm sm:grid-cols-2">
                <div>
                  <dt>Original order value</dt>
                  <dd className="font-bold">
                    <MoneyText value={terms.original_order_value} />
                  </dd>
                </div>
                <div>
                  <dt>Proposed order value</dt>
                  <dd className="font-bold">
                    <MoneyText value={terms.proposed_order_value} />
                  </dd>
                </div>
                <div>
                  <dt>Eligible payment to transfer</dt>
                  <dd className="font-bold">
                    <MoneyText value={terms.eligible_transferred_payment} />
                  </dd>
                </div>
                <div>
                  <dt>Outstanding after transfer</dt>
                  <dd className="font-bold">
                    <MoneyText value={terms.outstanding_balance} />
                  </dd>
                </div>
                <div>
                  <dt>Refundable excess</dt>
                  <dd className="font-bold">
                    <MoneyText value={terms.excess_refundable_amount} />
                  </dd>
                </div>
                <div>
                  <dt>Proposal expires</dt>
                  <dd className="font-bold">
                    {new Date(terms.expires_at).toLocaleString("en-NG", { timeZone: "Africa/Lagos" })}
                  </dd>
                </div>
              </dl>
              <p className="text-xs text-[var(--muted)]">
                Currency: {terms.currency} · Pricing revision: {terms.pricing_revision.slice(0, 12)}
              </p>
            </>
          ) : (
            <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
              This proposal needs an updated financial statement before it can be accepted. Please contact
              support.
            </p>
          )}
          {proposal.offered_terms_snapshot.items?.length ? (
            <div>
              <h3 className="font-semibold">Replacement items</h3>
              <ul className="mt-2 space-y-1 text-sm">
                {proposal.offered_terms_snapshot.items.map((item, index) => (
                  <li key={index}>
                    {item.product_name} · {item.variant_name} × {item.quantity}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {proposal.offered_terms_snapshot.shipping_method && (
            <p className="text-sm">Shipping channel: {proposal.offered_terms_snapshot.shipping_method}</p>
          )}
          {proposal.offered_terms_snapshot.estimated_arrival_at && (
            <p className="text-sm">
              Expected arrival:{" "}
              {new Date(proposal.offered_terms_snapshot.estimated_arrival_at).toLocaleDateString("en-NG", {
                timeZone: "Africa/Lagos",
              })}
            </p>
          )}
          {proposal.status === "pending" && (
            <div className="space-y-3 border-t pt-4">
              <label className="flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(event) => setConsent(event.target.checked)}
                />
                <span>
                  I have reviewed the replacement order value, transferred payment, outstanding balance,
                  refundable excess and expiry. I agree to join the next batch.
                </span>
              </label>
              <div className="flex flex-wrap gap-2">
                <Button disabled={pending || !consent || !terms} onClick={() => void decide("accept")}>
                  Accept replacement terms
                </Button>
                <Button variant="outline" disabled={pending} onClick={() => void decide("decline")}>
                  Decline
                </Button>
              </div>
            </div>
          )}
        </section>
      )}
    </StoreContainer>
  );
}
