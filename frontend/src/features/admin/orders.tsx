"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { OrderBrowser, nextStep } from "./order-browser";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  DataTable,
  DateText,
  ErrorNotice,
  Money,
  QueryPanel,
  SectionHeading,
  Status,
  useAdminMutation,
  useAllowed,
  useResource,
  type Page,
} from "./shared";
import { canOfferCompletion } from "./contracts";
import { AssistedOrder } from "./assisted-order";

interface OrderItem {
  id: string;
  product_name: string;
  variant_name: string;
  variant_attributes: Record<string, string>;
  sku: string;
  quantity: number;
  unit_price: string;
  unit_shipping_fee: string;
  reservation_status: string;
}
interface OrderDetail {
  id: string;
  reference: string;
  customer_id: string;
  customer_name: string;
  customer_phone: string;
  customer_email: string;
  status: string;
  purchase_type: string;
  source: string;
  batch_id: string | null;
  moq_campaign_id: string | null;
  fulfilment_method: string;
  subtotal: string;
  shipping_total: string;
  total_amount: string;
  paid_amount: string;
  outstanding_balance: string;
  currency: string;
  required_deposit_percentage: string;
  refund_percentage: string;
  quote_expires_at: string;
  items: OrderItem[];
}
interface Created {
  orders: { id: string; reference: string; total_amount: string }[];
}
interface OrderPayment {
  id: string;
  reference: string;
  status: string;
  amount: string;
  applied_amount: string;
  currency: string;
  requires_review: boolean;
  created_at: string;
}
interface BatchLabel {
  id: string;
  reference: string;
  name: string;
}
interface CampaignLabel {
  id: string;
  name: string;
}
export function OrdersPage() {
  const allowed = useAllowed("orders.read");
  const canCreate = useAllowed("orders.create");
  const canUpdate = useAllowed("orders.update");
  const canFulfil = useAllowed("orders.fulfil");
  const canResolutions = useAllowed("refunds.read", "rollovers.read");
  const canReadPayments = useAllowed("payments.read");
  const canReadBatches = useAllowed("batches.read");
  const canReadCampaigns = useAllowed("moq_campaigns.read");
  const searchParams = useSearchParams();
  const linkedId = searchParams.get("id");
  const [selected, setSelected] = useState<string | null>(linkedId);
  const [creating, setCreating] = useState(searchParams.get("create") === "1");
  const [created, setCreated] = useState<Created | null>(null);
  const [method, setMethod] = useState("pickup");
  const [reason, setReason] = useState("");
  const [initiator, setInitiator] = useState("business");
  const action = useAdminMutation();
  const initial = Object.fromEntries(
    [...searchParams.entries()].filter(([k]) =>
      [
        "sales",
        "variant_id",
        "queue",
        "status",
        "batch_id",
        "campaign_id",
        "payment_state",
        "method",
        "purchase_type",
        "start_date",
        "end_date",
        "product",
        "search",
        "shipping",
      ].includes(k),
    ),
  );
  const detail = useResource<OrderDetail>(["order", selected], selected ? `/admin/orders/${selected}` : null);
  const payments = useResource<Page<OrderPayment>>(
    ["order-payments", selected],
    selected && canReadPayments ? `/admin/payments?order_id=${selected}&limit=100` : null,
  );
  const batch = useResource<BatchLabel>(
    ["order-batch", detail.data?.batch_id],
    detail.data?.batch_id && canReadBatches ? `/admin/batches/${detail.data.batch_id}` : null,
  );
  const campaign = useResource<CampaignLabel>(
    ["order-campaign", detail.data?.moq_campaign_id],
    detail.data?.moq_campaign_id && canReadCampaigns
      ? `/admin/moq-campaigns/${detail.data.moq_campaign_id}`
      : null,
  );
  if (!allowed) return <Card role="alert">Order access is unavailable.</Card>;
  return (
    <div className="space-y-5">
      <SectionHeading
        title="Orders"
        description="Find customer orders, check payment and prepare fulfilment."
        action={
          canCreate ? (
            <Button onClick={() => setCreating((value) => !value)}>
              {creating ? "Close order form" : "Create staff order"}
            </Button>
          ) : undefined
        }
      />
      {creating && (
        <AssistedOrder
          initialCustomerId={searchParams.get("customer")}
          done={(result) => {
            setCreating(false);
            setCreated(result);
            if (result.orders[0]) setSelected(result.orders[0].id);
          }}
        />
      )}
      {created && (
        <Card className="space-y-2 border-green-200 bg-green-50">
          <h3 className="font-semibold">Order created</h3>
          <p className="text-sm">
            Give the customer each reference below. They can enter a reference and their phone number on the
            tracking page to pay online. Keep their phone number out of shared links.
          </p>
          {created.orders.map((order) => (
            <p key={order.id} className="text-sm">
              <strong>{order.reference}</strong> · total <Money value={order.total_amount} /> ·{" "}
              <Link className="text-brand underline" href="/orders/track">
                Customer tracking and payment
              </Link>
            </p>
          ))}
        </Card>
      )}
      <OrderBrowser
        key={searchParams.toString()}
        initial={initial}
        onSelect={(id) => {
          setSelected(id);
          setReason("");
          setMethod("pickup");
          requestAnimationFrame(() =>
            document.getElementById("order-detail")?.scrollIntoView({ block: "start" }),
          );
        }}
      />
      <div id="order-detail" className="scroll-mt-24" />
      {selected && (
        <QueryPanel query={detail}>
          {(order) => (
            <Card className="space-y-5">
              <div className="flex flex-wrap justify-between gap-3">
                <div>
                  <h3 className="text-xl font-bold">Order {order.reference}</h3>
                  <p className="text-sm text-muted">
                    {order.source} · {order.purchase_type.replaceAll("_", " ")}
                  </p>
                </div>
                <Status value={order.status} />
              </div>
              <div className="rounded-lg border bg-canvas p-3 text-sm">
                <strong>Next step · </strong>
                {nextStep(
                  order.status,
                  payments.data?.items.some((p) => p.requires_review)
                    ? "Review required"
                    : payments.data?.items.some((p) => p.status === "pending")
                      ? "Verifying"
                      : Number(order.outstanding_balance) === 0
                        ? "Paid"
                        : "Unpaid",
                  order.purchase_type,
                )}
                {order.status === "pending" && (
                  <>
                    {" "}
                    · Payment deadline <DateText value={order.quote_expires_at} />
                  </>
                )}
                {payments.data?.items.some((p) => p.requires_review) && (
                  <Link
                    className="ml-2 font-semibold text-brand underline"
                    href={"/payments?review=true&order=" + order.id}
                  >
                    Review payment
                  </Link>
                )}
              </div>
              <p className="text-sm">
                Customer: {order.customer_name} · {order.customer_phone} · {order.customer_email}
              </p>
              <p className="text-sm">
                Subtotal <Money value={order.subtotal} /> · shipping <Money value={order.shipping_total} /> ·
                total{" "}
                <strong>
                  <Money value={order.total_amount} />
                </strong>
              </p>
              <p className="text-sm">
                {order.batch_id ? (
                  <>
                    Batch:{" "}
                    {batch.data
                      ? `${batch.data.reference} · ${batch.data.name}`
                      : batch.isPending && canReadBatches
                        ? "Loading batch…"
                        : "Batch details unavailable"}
                  </>
                ) : (
                  "Available stock"
                )}
                {order.moq_campaign_id && (
                  <>
                    {" "}
                    · Campaign:{" "}
                    {campaign.data?.name ??
                      (campaign.isPending && canReadCampaigns
                        ? "Loading campaign…"
                        : "Campaign details unavailable")}
                  </>
                )}
              </p>
              <p className="text-sm">
                Goods state: <Status value={order.status} /> · fulfilment method:{" "}
                <Status value={order.fulfilment_method} />
              </p>
              <div className="grid gap-3 rounded-lg bg-canvas p-3 text-sm sm:grid-cols-3">
                <p>
                  Order value:{" "}
                  <strong>
                    <Money value={order.total_amount} currency={order.currency} />
                  </strong>
                </p>
                <p>
                  Accepted credit:{" "}
                  <strong>
                    <Money value={order.paid_amount} currency={order.currency} />
                  </strong>
                </p>
                <p>
                  Outstanding:{" "}
                  <strong>
                    <Money value={order.outstanding_balance} currency={order.currency} />
                  </strong>
                </p>
              </div>
              <p className="text-xs text-muted">
                Goods ready and payment complete are separate checks. Full payment is required before
                collection completion.
              </p>
              <details className="text-xs text-muted">
                <summary className="cursor-pointer">Technical details</summary>
                <p>Order ID: {order.id}</p>
              </details>
              <div className="space-y-2">
                <h4 className="font-semibold">Historical items and agreed prices</h4>
                <DataTable
                  rows={order.items}
                  columns={[
                    { accessorKey: "product_name", header: "Product" },
                    { accessorKey: "variant_name", header: "Variant" },
                    { accessorKey: "sku", header: "SKU" },
                    { accessorKey: "quantity", header: "Quantity" },
                    {
                      accessorKey: "unit_price",
                      header: "Unit price",
                      cell: ({ row }) => <Money value={row.original.unit_price} />,
                    },
                    {
                      accessorKey: "unit_shipping_fee",
                      header: "Shipping",
                      cell: ({ row }) => <Money value={row.original.unit_shipping_fee} />,
                    },
                    { accessorKey: "reservation_status", header: "Reservation" },
                  ]}
                />
              </div>
              {canReadPayments && (
                <div className="space-y-2">
                  <h4 className="font-semibold">Payment attempts</h4>
                  <QueryPanel query={payments} empty="No payment attempts for this order.">
                    {(page) => (
                      <DataTable
                        rows={page.items}
                        columns={[
                          { accessorKey: "reference", header: "Provider reference" },
                          {
                            accessorKey: "amount",
                            header: "Requested",
                            cell: ({ row }) => (
                              <Money value={row.original.amount} currency={row.original.currency} />
                            ),
                          },
                          {
                            accessorKey: "applied_amount",
                            header: "Accepted",
                            cell: ({ row }) => (
                              <Money value={row.original.applied_amount} currency={row.original.currency} />
                            ),
                          },
                          {
                            accessorKey: "status",
                            header: "Provider status",
                            cell: ({ row }) => (
                              <Status
                                value={row.original.requires_review ? "Needs review" : row.original.status}
                              />
                            ),
                          },
                          {
                            accessorKey: "requires_review",
                            header: "Review",
                            cell: ({ row }) => (
                              <Status value={row.original.requires_review ? "Review required" : "Clear"} />
                            ),
                          },
                          {
                            accessorKey: "created_at",
                            header: "Started",
                            cell: ({ row }) => <DateText value={row.original.created_at} />,
                          },
                        ]}
                      />
                    )}
                  </QueryPanel>
                </div>
              )}
              <div className="flex flex-wrap gap-2">
                {canFulfil && ["confirmed", "procured", "in_transit"].includes(order.status) && (
                  <Button
                    onClick={() =>
                      void action.execute({
                        path: `/admin/orders/${order.id}/ready`,
                        method: "POST",
                        confirm: "Mark goods ready? Backend verifies stock or procurement receipts.",
                      })
                    }
                  >
                    Mark ready
                  </Button>
                )}
                {canFulfil && canOfferCompletion(order.status) && (
                  <Button
                    onClick={() =>
                      void action.execute({
                        path: `/admin/orders/${order.id}/complete`,
                        method: "POST",
                        confirm: "Complete fulfilment? The backend will reject any outstanding balance.",
                      })
                    }
                  >
                    Complete collection or delivery
                  </Button>
                )}
                {canReadPayments && (
                  <Button variant="outline" asChild>
                    <Link href={`/payments?order=${order.id}`}>View payments</Link>
                  </Button>
                )}
                {canResolutions && (
                  <Button variant="outline" asChild>
                    <Link href={`/admin/refunds?order_id=${order.id}`}>Refunds and rollovers</Link>
                  </Button>
                )}
              </div>
              {canUpdate && !["completed", "cancelled", "expired", "rolled_over"].includes(order.status) && (
                <div className="space-y-3 border-t border-line pt-4">
                  <h4 className="font-semibold">Fulfilment method</h4>
                  <div className="flex gap-2">
                    <select
                      className="rounded-lg border border-line p-2.5"
                      value={method}
                      onChange={(e) => setMethod(e.target.value)}
                    >
                      <option value="pickup">Pickup</option>
                      <option value="delivery">Delivery</option>
                    </select>
                    <Button
                      variant="outline"
                      onClick={() =>
                        void action.execute({
                          path: `/admin/orders/${order.id}/fulfilment`,
                          method: "PATCH",
                          body: { fulfilment_method: method },
                          confirm: "Change this order's fulfilment method?",
                        })
                      }
                    >
                      Update method
                    </Button>
                  </div>
                  <h4 className="font-semibold">Cancel order</h4>
                  <div className="flex flex-wrap gap-2">
                    <Input
                      className="max-w-sm"
                      placeholder="Cancellation reason"
                      aria-label="Cancellation reason"
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                    />
                    <select
                      className="rounded-lg border border-line p-2.5"
                      aria-label="Cancellation initiator"
                      value={initiator}
                      onChange={(e) => setInitiator(e.target.value)}
                    >
                      <option value="business">Business</option>
                      <option value="customer">Customer</option>
                    </select>
                    <Button
                      variant="outline"
                      disabled={reason.trim().length < 3}
                      onClick={() =>
                        void action.execute({
                          path: `/admin/orders/${order.id}/cancel`,
                          method: "POST",
                          body: { reason, initiator },
                          confirm:
                            "Cancel this order? Paid orders may require owner authorization and refund processing.",
                        })
                      }
                    >
                      Cancel order
                    </Button>
                  </div>
                </div>
              )}
              <ErrorNotice error={action.error} />
            </Card>
          )}
        </QueryPanel>
      )}
    </div>
  );
}
