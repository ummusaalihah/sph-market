"use client";
import { botUrl, useStoreConfig } from "./store-config";
import { subscribe } from "./journey";
import { useState, useRef } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import { publicError } from "./api";
import { MoneyText, Photo, offerLabel } from "./ui";
import {
  checkoutURL,
  disclosure,
  guestInit,
  guest,
  kobo,
  decimal,
  pay,
  wat,
  type Summary,
  type Attempt,
  type Proof,
} from "./journey";
function Pay({ order, proof }: { order: Summary; proof: Proof }) {
  const max = kobo(order.outstanding_balance),
    min =
      order.purchase_type === "in_stock"
        ? max
        : Math.max(1, kobo(order.required_initial_payment) - kobo(order.paid_amount));
  const [amount, set] = useState(decimal(min === 1 ? max : min)),
    [error, fail] = useState(""),
    [busy, lock] = useState(false);
  const retry = useRef({ amount: "", key: "" });
  return (
    <form
      className="space-y-3 rounded-lg bg-[var(--mint)] p-4"
      onSubmit={async (e) => {
        e.preventDefault();
        if (busy) return;
        lock(true);
        fail("");
        try {
          if (retry.current.amount !== amount) retry.current = { amount, key: crypto.randomUUID() };
          await pay(proof, amount, retry.current.key);
        } catch (err) {
          fail(publicError(err));
          lock(false);
        }
      }}
    >
      {min < max && (
        <label>
          Amount to pay (₦)
          <input
            className="ml-2 w-36 rounded border bg-white p-2"
            type="number"
            required
            step=".01"
            min={decimal(min)}
            max={decimal(max)}
            value={amount}
            onChange={(e) => set(e.target.value)}
          />
          {kobo(amount) >= min && kobo(amount) <= max && (
            <span className="block">
              Remaining <MoneyText value={decimal(max - kobo(amount))} />
            </span>
          )}
        </label>
      )}
      <p className="text-sm">{disclosure}</p>
      <Button disabled={busy}>
        {kobo(order.paid_amount) > 0 ? "Pay balance" : "Pay now"} · <MoneyText value={amount} />
      </Button>
      {error && <p role="alert">{error}</p>}
    </form>
  );
}
function Receipt({ order: o, attempt: a, proof }: { order: Summary; attempt: Attempt; proof: Proof }) {
  const [error, fail] = useState("");
  async function download() {
    try {
      const response = await api.requestRaw(
        "/guest/receipt",
        guestInit({ ...proof, payment_reference: a.reference }),
        { auth: false },
      );
      const url = URL.createObjectURL(await response.blob()),
        link = document.createElement("a");
      link.href = url;
      link.download = "SPH-receipt.pdf";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    } catch (e) {
      fail(publicError(e));
    }
  }
  return (
    <details className="rounded-lg border border-green-200 bg-white p-3">
      <summary className="cursor-pointer font-bold text-green-800">
        View receipt · <MoneyText value={a.credited} /> · {wat(a.issued_at)}
      </summary>
      <article className="mt-4 space-y-2 break-words">
        <h3 className="text-xl font-bold">SPH Market · Payment receipt</h3>
        <p>{a.receipt}</p>
        <p>
          Order {o.reference} · {a.receipt_method ?? o.fulfilment_method}
        </p>
        <p>
          {a.masked_customer} ·{" "}
          {a.balance_at_issue == null
            ? "Payment confirmed"
            : Number(a.balance_at_issue) > 0
              ? "Partially paid"
              : "Paid in full"}{" "}
          · {wat(a.issued_at)} · {o.currency}
        </p>
        {o.items.map((i) => (
          <p key={i.sku}>
            {i.product_name} · {i.variant_name} × {i.quantity} · <MoneyText value={i.unit_price} /> each
            {Number(i.unit_shipping_fee) > 0 && (
              <>
                {" "}
                + <MoneyText value={i.unit_shipping_fee} /> shipping each
              </>
            )}
          </p>
        ))}
        <p>
          Subtotal <MoneyText value={o.subtotal} />{" "}
          {Number(o.shipping_total) > 0 && (
            <>
              · Shipping <MoneyText value={o.shipping_total} />
            </>
          )}{" "}
          · Total <MoneyText value={o.total_amount} />
        </p>
        <p>
          {a.combined_reference ? "Allocated to this order" : "This payment"} <MoneyText value={a.paid} />{" "}
          {a.buyer_fee && (
            <>
              {" "}
              · Includes <MoneyText value={a.buyer_fee} /> processing fee
            </>
          )}
          {Number(a.credited) !== Number(a.paid) && (
            <>
              · Credited <MoneyText value={a.credited} />
            </>
          )}
        </p>
        <p>
          Balance at issue {a.balance_at_issue ? <MoneyText value={a.balance_at_issue} /> : "unavailable"}
        </p>
        {Number(a.prior) > 0 && (
          <p>
            Prior credits <MoneyText value={a.prior} />
          </p>
        )}
        <Button onClick={download}>Download PDF</Button>
        {error && <p role="alert">{error}</p>}
      </article>
    </details>
  );
}
export function paymentLabel(a: Attempt) {
  return a.review
    ? "Under review"
    : a.receipt
      ? "Payment confirmed"
      : a.status === "failed"
        ? "Payment failed"
        : a.status === "abandoned"
          ? "Payment cancelled"
          : "Payment pending";
}
export function OrderCard({
  selecting = false,
  initial,
  phone,
  returnRef,
}: {
  selecting?: boolean;
  initial: Summary;
  phone?: string;
  returnRef?: string;
}) {
  const { data } = useStoreConfig();
  const bot = botUrl(data);
  const support = data?.support_email ? "mailto:" + data.support_email : bot;
  const [updated, update] = useState<Summary | null>(null),
    [error, fail] = useState(""),
    [busy, lock] = useState(false),
    [copied, copy] = useState(false);
  const o = updated ?? initial,
    proof = { order_reference: o.reference, phone_number: phone };
  const reviewing = o.attempts.some((a) => a.review);
  async function check(a: Attempt) {
    lock(true);
    fail("");
    try {
      update(await guest<Summary>("verify", { ...proof, payment_reference: a.reference }));
    } catch (e) {
      fail(publicError(e));
    } finally {
      lock(false);
    }
  }
  return (
    <article className="min-w-0 space-y-4 rounded-xl border border-stone-200 bg-white p-4 [overflow-wrap:anywhere] sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {subscribe && (
          <p className="text-sm">
            <a className="underline" href={subscribe} target="_blank" rel="noopener noreferrer">
              Enable automatic WhatsApp updates and receipts
            </a>{" "}
            from your order number. Send STOP to opt out.
          </p>
        )}
        <h2 className="text-xl font-bold">
          {offerLabel(o.purchase_type)} {o.batch?.shipping_method}
        </h2>
        <span
          className={
            "rounded px-2 py-1 text-sm font-bold " +
            (["completed", "ready"].includes(o.status)
              ? "bg-green-100 text-green-900"
              : o.status === "pending"
                ? "bg-amber-100 text-amber-900"
                : ["expired", "cancelled", "rolled_over"].includes(o.status)
                  ? "bg-stone-100"
                  : "bg-sky-100 text-sky-900")
          }
        >
          {reviewing
            ? "Payment under review"
            : o.status === "pending"
              ? "Order placed · awaiting payment"
              : o.status.replaceAll("_", " ")}
        </span>
      </div>
      <p className="text-sm">
        Order {o.reference}{" "}
        <button
          className="font-bold underline"
          onClick={() =>
            navigator.clipboard.writeText(o.reference).then(
              () => copy(true),
              () => fail("Select the reference to copy it."),
            )
          }
        >
          {copied ? "Copied" : "Copy"}
        </button>
      </p>
      {o.items.map((i, n) => (
        <div key={n} className="flex items-center gap-3">
          <Photo src={i.image} alt={i.product_name} className="size-14 shrink-0 rounded" />
          {i.product_name} · {i.variant_name} × {i.quantity}
        </div>
      ))}
      <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
        {[
          ["Total", o.total_amount],
          ["Payments applied", o.cash],
          ["Balance", o.outstanding_balance],
          ["Collectible", o.collectible],
          ["Transferred in", o.transferred_in],
          ["Transferred out", o.transferred_out],
          ["Refunded", o.refunded],
        ].map(([label, value], i) =>
          i < 3 || (i === 3 && value !== o.outstanding_balance) || (i > 3 && Number(value) > 0) ? (
            <p key={label}>
              {label}
              <strong className="block text-base">
                <MoneyText value={value} />
              </strong>
            </p>
          ) : null,
        )}
      </div>
      {reviewing && (
        <p className="rounded-lg bg-amber-50 p-3 text-amber-950">
          We’re checking your payment. Please don’t pay again. Contact support with your order reference if
          you need help.
        </p>
      )}
      {!reviewing && o.deadline && (
        <p>
          {Date.parse(o.deadline) <= Date.now() ? "Payment window ended" : "First payment deadline"} ·{" "}
          {wat(o.deadline)}
        </p>
      )}
      {o.attempts.map((a) => (
        <div key={a.reference} className="space-y-2">
          <p
            className={
              a.receipt
                ? "text-green-800"
                : a.review || a.status === "pending"
                  ? "text-amber-900"
                  : "text-red-800"
            }
          >
            {paymentLabel(a)} · {a.receipt ? "Credited" : "Requested"}{" "}
            <MoneyText value={a.receipt ? a.credited : a.requested} />
          </p>
          {a.combined_reference && (
            <p className="break-all text-xs text-stone-600">
              Combined payment · <MoneyText value={a.combined_total} /> before fees · {a.combined_reference}
            </p>
          )}
          {a.receipt ? (
            <Receipt order={o} attempt={a} proof={proof} />
          ) : (
            a.status === "pending" &&
            !a.review && (
              <>
                {a.reference !== returnRef && (
                  <Button variant="outline" disabled={busy} onClick={() => check(a)}>
                    Check status
                  </Button>
                )}
                {a.resume_url && a.reference !== returnRef && (
                  <>
                    <p className="text-sm">{disclosure}</p>
                    <Button
                      onClick={() => {
                        try {
                          location.assign(checkoutURL(a.resume_url!, a.reference));
                        } catch (e) {
                          fail(publicError(e));
                        }
                      }}
                    >
                      {a.combined_reference ? "Resume combined payment" : "Resume payment"}
                    </Button>
                  </>
                )}
              </>
            )
          )}
        </div>
      ))}
      {error && <p role="alert">{error}</p>}
      {!selecting && o.can_pay && !reviewing && <Pay key={o.outstanding_balance} order={o} proof={proof} />}
      <details>
        <summary className="cursor-pointer font-bold">Track order · {o.fulfilment_method}</summary>
        <ol className="my-3 space-y-2 border-l-2 border-sky-700 pl-4">
          {o.timeline.map((t) => (
            <li key={t.label}>
              {t.label} · <time dateTime={t.at}>{wat(t.at)}</time>
            </li>
          ))}
        </ol>
        {o.batch?.estimated_arrival_at && <p>Estimated arrival {wat(o.batch.estimated_arrival_at)}</p>}
      </details>
      {o.status === "awaiting_moq_resolution" && (
        <p>Group goal missed. Contact support to review refund options.</p>
      )}
      {o.rollover_available && (
        <Link className="block underline" href="/rollover-consent">
          Review offer to join next batch
        </Link>
      )}
      {support && (
        <a
          className="block underline"
          href={support}
          target={support.startsWith("https://") ? "_blank" : undefined}
          rel="noopener noreferrer"
        >
          Contact support
        </a>
      )}
    </article>
  );
}
