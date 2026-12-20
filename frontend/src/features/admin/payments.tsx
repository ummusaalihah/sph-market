"use client";
import { confirmAction } from "@/components/confirmation";

import { api } from "@/lib/api/client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  DataTable,
  DateText,
  ErrorNotice,
  Money,
  Pager,
  QueryPanel,
  SectionHeading,
  Status,
  useAdminMutation,
  useAllowed,
  useResource,
  type Page,
} from "./shared";

interface PaymentRow {
  combined_reference?: string | null;
  combined_total?: string | null;
  id: string;
  order_id: string;
  order_reference: string;
  customer_name: string;
  reference: string;
  status: string;
  amount: string;
  applied_amount: string;
  currency: string;
  requires_review: boolean;
  reconciliation_reason?: string | null;
  created_at: string;
}
interface PaymentDetail extends PaymentRow {
  applied_amount: string;
  actual_received_amount?: string | null;
  actual_received_currency?: string | null;
  reconciliation_reason?: string | null;
  provider_fee?: string | null;
  net_amount?: string | null;
  reviewed_at?: string | null;
}

function reviewLabel(p: PaymentRow) {
  return p.requires_review
    ? p.status === "successful"
      ? "Received · review required"
      : "Review required"
    : p.status;
}
function reasonText(p: PaymentRow) {
  return p.reconciliation_reason === "amount_mismatch"
    ? "Received amount differs from expected"
    : (p.reconciliation_reason?.replaceAll("_", " ") ?? "Check provider details");
}
export function PaymentsPage() {
  const resend = useAllowed("notifications.retry");
  const [receiptMessage, report] = useState("");
  const allowed = useAllowed("payments.read");
  const canVerify = useAllowed("payments.verify");
  const canReconcile = useAllowed("payments.reconcile");
  const searchParams = useSearchParams();
  const linkedOrder = searchParams.get("order");
  const [offset, setOffset] = useState(0);
  const [status, setStatus] = useState("");
  const [review, setReview] = useState(searchParams.get("review") === "true" ? "true" : "");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  function open(id: string) {
    setSelected(id);
    setReason("");
    report("");
    requestAnimationFrame(() =>
      document.getElementById("payment-detail")?.scrollIntoView({ block: "start" }),
    );
  }
  const action = useAdminMutation();
  const params = new URLSearchParams({ limit: "20", offset: String(offset) });
  if (status) params.set("status", status);
  if (review) params.set("requires_review", review);
  if (linkedOrder) params.set("order_id", linkedOrder);
  if (search.trim()) params.set("search", search.trim());
  const list = useResource<Page<PaymentRow>>(
    ["payments", params.toString()],
    allowed ? `/admin/payments?${params}` : null,
  );
  const detail = useResource<PaymentDetail>(
    ["payment", selected],
    selected ? `/admin/payments/${selected}` : null,
  );
  if (!allowed) return <Card role="alert">Payment access is unavailable.</Card>;
  return (
    <div className="space-y-5">
      <SectionHeading
        title="Payments"
        description="Check provider receipts and the amount credited to each order."
      />
      {linkedOrder && (
        <Card className="text-sm">
          Showing payments for the selected order.{" "}
          <Link className="text-brand underline" href="/payments">
            Show all payments
          </Link>
        </Card>
      )}
      <div className="flex flex-wrap gap-3">
        <Input
          type="search"
          className="max-w-sm"
          aria-label="Search payments"
          placeholder="Order, customer or payment reference"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
            setOffset(0);
          }}
        />
        <select
          aria-label="Payment status"
          className="rounded-lg border border-line p-2.5"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value);
            setOffset(0);
          }}
        >
          <option value="">All statuses</option>
          {[
            "review required",
            "received · review required",
            "needs review",
            "part paid",
            "verifying",
            "pending",
            "successful",
            "failed",
            "abandoned",
          ].map((value) => (
            <option key={value} value={value}>
              {value}
            </option>
          ))}
        </select>
        <select
          aria-label="Review filter"
          className="rounded-lg border border-line p-2.5"
          value={review}
          onChange={(e) => {
            setReview(e.target.value);
            setOffset(0);
          }}
        >
          <option value="">All review states</option>
          <option value="true">Needs review</option>
          <option value="false">No review flag</option>
        </select>
      </div>
      <QueryPanel query={list} empty="No payments match the filters.">
        {(page) => (
          <>
            <DataTable
              rows={page.items}
              onSelect={(row) => open(row.id)}
              columns={[
                {
                  accessorKey: "reference",
                  header: "Payment reference",
                  cell: ({ row }) => (
                    <div className="break-all">
                      {row.original.reference}
                      {row.original.combined_reference && (
                        <strong className="block text-xs text-brand">Combined payment</strong>
                      )}
                    </div>
                  ),
                },
                { accessorKey: "order_reference", header: "Order" },
                { accessorKey: "customer_name", header: "Customer" },
                {
                  accessorKey: "amount",
                  header: "Expected",
                  cell: ({ row }) => <Money value={row.original.amount} currency={row.original.currency} />,
                },
                {
                  accessorKey: "applied_amount",
                  header: "Applied",
                  cell: ({ row }) => (
                    <Money value={row.original.applied_amount} currency={row.original.currency} />
                  ),
                },
                {
                  accessorKey: "status",
                  header: "Status",
                  cell: ({ row }) => (
                    <>
                      <Status value={reviewLabel(row.original)} />
                      {row.original.requires_review && (
                        <p className="mt-1 text-xs text-amber-900">{reasonText(row.original)}</p>
                      )}
                    </>
                  ),
                },
                {
                  accessorKey: "requires_review",
                  header: "Review",
                  cell: ({ row }) => (
                    <button
                      className="font-semibold text-brand underline"
                      onClick={(e) => {
                        e.stopPropagation();
                        open(row.original.id);
                      }}
                    >
                      {row.original.requires_review ? "Review payment" : "Details"}
                    </button>
                  ),
                },
                {
                  accessorKey: "created_at",
                  header: "Created",
                  cell: ({ row }) => <DateText value={row.original.created_at} />,
                },
              ]}
            />
            <Pager page={page} onChange={setOffset} />
          </>
        )}
      </QueryPanel>
      <div id="payment-detail" className="scroll-mt-24" />
      {selected && (
        <QueryPanel query={detail}>
          {(payment) => (
            <Card className="space-y-4">
              <h3 className="break-all text-xl font-bold">Payment {payment.reference}</h3>
              {payment.combined_reference && (
                <div className="rounded-lg border bg-canvas p-3 text-sm">
                  <strong>
                    Shared checkout · <Money value={payment.combined_total} />
                  </strong>
                  <p className="break-all">Provider reference · {payment.combined_reference}</p>
                  <p>
                    Expected and credited amounts below are for this order. Provider receipt and fees cover
                    the whole checkout. Reverification checks all linked orders together.
                  </p>
                </div>
              )}
              {Number(payment.applied_amount) > 0 && (
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="outline"
                    onClick={async () => {
                      try {
                        const url = URL.createObjectURL(
                          await api.download("/admin/payments/" + payment.id + "/receipt"),
                        );
                        const a = document.createElement("a");
                        a.href = url;
                        a.download = "SPH-receipt.pdf";
                        a.click();
                        setTimeout(() => URL.revokeObjectURL(url), 30000);
                      } catch {
                        report("Receipt unavailable. Retry shortly.");
                      }
                    }}
                  >
                    Download receipt
                  </Button>
                  {resend && (
                    <Button
                      disabled={action.pending}
                      onClick={async () => {
                        if (
                          await confirmAction(
                            "Resend this payment notification to the original WhatsApp number?",
                          )
                        ) {
                          report("");
                          if (
                            await action.execute({
                              path: "/admin/payments/" + payment.id + "/receipt/resend",
                              method: "POST",
                              body: {},
                            })
                          )
                            report("Queued for delivery");
                        }
                      }}
                    >
                      Resend via WhatsApp
                    </Button>
                  )}
                  <p role="status">{receiptMessage}</p>
                </div>
              )}
              <p className="text-sm">
                Order:{" "}
                <Link className="text-brand underline" href={`/orders?id=${payment.order_id}`}>
                  {payment.order_reference}
                </Link>{" "}
                · {payment.customer_name}
              </p>
              <div className="grid gap-3 text-sm sm:grid-cols-3">
                <p>
                  Expected:{" "}
                  <strong>
                    <Money value={payment.amount} currency={payment.currency} />
                  </strong>
                </p>
                <p>
                  Credited to order:{" "}
                  <strong>
                    <Money value={payment.applied_amount} currency={payment.currency} />
                  </strong>
                </p>
                <p>
                  Status: <Status value={reviewLabel(payment)} />
                </p>
              </div>
              {payment.requires_review && (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
                  <strong>{reasonText(payment)}</strong>
                  <p>Provider status · {payment.status}</p>
                  <p>
                    Reverify with the provider. If the payment remains flagged, check the transaction and
                    order terms before fulfilment. Acknowledging only records your review.
                  </p>
                </div>
              )}
              {payment.actual_received_amount !== undefined && (
                <div className="grid gap-3 rounded-lg bg-canvas p-3 text-sm sm:grid-cols-3">
                  {(
                    [
                      ["Provider received", payment.actual_received_amount],
                      ["Provider fee", payment.provider_fee],
                      ["Net after fee", payment.net_amount],
                    ] as const
                  ).map(([label, value]) => (
                    <div key={label}>
                      {label}
                      <strong className="block">
                        {value == null ? (
                          "Not reported"
                        ) : (
                          <Money
                            value={value}
                            currency={payment.actual_received_currency ?? payment.currency}
                          />
                        )}
                      </strong>
                    </div>
                  ))}
                </div>
              )}
              <p className="text-sm">
                Reconciliation: <Status value={payment.requires_review ? "Needs review" : "No review flag"} />{" "}
                · reviewed <DateText value={payment.reviewed_at} />
              </p>
              <div className="flex flex-wrap gap-2">
                {canVerify && (
                  <Button
                    disabled={action.pending}
                    onClick={() =>
                      void action.execute({
                        path: `/admin/payments/${payment.id}/verify`,
                        method: "POST",
                        confirm: "Reverify this payment with the provider?",
                      })
                    }
                  >
                    Reverify with provider
                  </Button>
                )}
                {canReconcile && payment.requires_review && (
                  <>
                    <Input
                      className="max-w-xs"
                      aria-label="Reconciliation reason"
                      placeholder="Review reason"
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                    />
                    <Button
                      variant="outline"
                      disabled={action.pending || reason.trim().length < 3}
                      onClick={() =>
                        void action.execute({
                          path: `/admin/payments/${payment.id}/reconcile`,
                          method: "POST",
                          body: { action: "acknowledge", reason },
                          confirm:
                            "Acknowledge this reconciliation case? This does not create payment credit.",
                        })
                      }
                    >
                      Acknowledge review
                    </Button>
                  </>
                )}
              </div>
              <ErrorNotice error={action.error} />
            </Card>
          )}
        </QueryPanel>
      )}
    </div>
  );
}
