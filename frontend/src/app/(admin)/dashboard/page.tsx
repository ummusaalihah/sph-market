"use client";

import Link from "next/link";
import { useState } from "react";
import { ArrowRight, CircleAlert, CircleCheck, PackageCheck, ShoppingCart, Wallet } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  DataTable,
  DateText,
  Money,
  QueryPanel,
  Status,
  useAllowed,
  useResource,
  type Page,
} from "@/features/admin/shared";
import {
  activityBuckets,
  presetRange,
  type ActivityDay,
  type RangePreset,
} from "@/features/admin/date-range";

interface Overview {
  incoming_stock_units: number;
  customers: number;
  previous_orders: number;
  top_variants: {
    variant_id: string;
    product_name: string;
    variant_name: string;
    sku: string;
    units: number;
  }[];
  orders: { total_orders: number; groups: { status: string; count: number; currency: string }[] };
  procurement: { batches_by_status: Record<string, number>; campaigns_by_status: Record<string, number> };
  accepted_payment_count: number;
  active_refund_obligation_count: number;
  pending_refund_approvals: number;
  pending_pricing_approvals: number;
  notifications_needing_review: number;
  batches_closing_soon: number;
  payment_reconciliation_count: number;
  orders_awaiting_collection: number;
  out_of_stock_variants: number;
}
import { FinancialSummary, type FinancialReport } from "@/features/admin/financial";
interface RecentOrder {
  id: string;
  reference: string;
  status: string;
  purchase_type: string;
  customer_name: string;
  total_amount: string;
  currency: string;
  paid_amount: string;
  outstanding_balance: string;
  created_at: string;
}
interface ActivitySeries {
  timezone: string;
  days: ActivityDay[];
}
interface CashSeries {
  currencies: string[];
  days: { date: string; cash: Record<string, string>; refunds: Record<string, string> }[];
}
interface Batch {
  id: string;
  reference: string;
  name: string;
  status: string;
  closes_at: string;
  shipping_method: string;
}
interface Campaign {
  id: string;
  name: string;
  status: string;
  qualified_quantity: number;
  min_quantity: number;
  qualification_mode: string;
  largest_qualified_order_units: number | null;
}

function Metric({
  label,
  href,
  value,
  note,
  icon: Icon,
  tone = "text-[#195b7e]",
}: {
  label: string;
  href?: string;
  value: React.ReactNode;
  note: string;
  icon: typeof Wallet;
  tone?: string;
}) {
  return (
    <Card className="relative min-w-0 p-4 hover:border-brand">
      {href && <Link className="absolute inset-0 rounded-xl" aria-label={label} href={href} />}
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs font-semibold text-muted">{label}</p>
        <Icon size={18} className={tone} aria-hidden="true" />
      </div>
      <div className="mt-3 text-2xl font-bold leading-tight tracking-tight sm:text-3xl">{value}</div>
      <p className="mt-1 text-xs text-muted">{note}</p>
    </Card>
  );
}
function CashChart({ series }: { series: CashSeries }) {
  const [currency, setCurrency] = useState("");
  const selected = series.currencies.includes(currency) ? currency : series.currencies[0];
  const values = series.days.map((day) => ({
    ...day,
    cashValue: Number(day.cash[selected] ?? 0),
    refundValue: Number(day.refunds[selected] ?? 0),
  }));
  const max = Math.max(0, ...values.flatMap((day) => [day.cashValue, day.refundValue]));
  const money = (value: number) =>
    new Intl.NumberFormat("en-NG", {
      style: "currency",
      currency: selected || "NGN",
      maximumFractionDigits: 0,
    }).format(value);
  return (
    <Card className="min-w-0 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-base font-bold">Cash and refunds</h2>
          <p className="mt-1 text-xs text-muted">
            Gross customer payments before fees and completed refunds · selected dates
          </p>
        </div>
        {series.currencies.length > 1 && (
          <select
            aria-label="Chart currency"
            className="rounded-lg border border-line bg-white p-2 text-sm"
            value={selected}
            onChange={(event) => setCurrency(event.target.value)}
          >
            {series.currencies.map((code) => (
              <option key={code} value={code}>
                {code}
              </option>
            ))}
          </select>
        )}
      </div>
      {!selected || max === 0 ? (
        <div className="mt-8 flex h-52 items-center justify-center rounded-lg bg-canvas text-sm text-muted">
          No verified cash or completed refunds for this period.
        </div>
      ) : (
        <>
          <div className="mt-6 flex min-w-0 gap-3">
            <div className="flex h-36 shrink-0 flex-col justify-between pb-5 text-[10px] text-muted">
              <span>{money(max)}</span>
              <span>{money(max / 2)}</span>
              <span>{money(0)}</span>
            </div>
            <div className="min-w-0 flex-1 overflow-x-auto">
              <div className="relative flex h-48 min-w-[520px] items-end gap-1 border-b border-line bg-[linear-gradient(to_bottom,transparent_49%,#e8edf1_50%,transparent_51%)] pb-5">
                {values.map((day, index) => (
                  <div
                    key={day.date}
                    className="relative flex min-w-3 flex-1 flex-col items-center justify-end gap-1"
                    title={`${day.date}: cash ${money(day.cashValue)}, refunds ${money(day.refundValue)}`}
                  >
                    <div className="flex h-40 w-full items-end justify-center gap-px">
                      <span
                        className="w-[38%] rounded-t bg-[#16806a]"
                        style={{ height: `${Math.max(day.cashValue ? 2 : 0, (day.cashValue / max) * 100)}%` }}
                      />
                      <span
                        className="w-[38%] rounded-t bg-[#d29a4b]"
                        style={{
                          height: `${Math.max(day.refundValue ? 2 : 0, (day.refundValue / max) * 100)}%`,
                        }}
                      />
                    </div>
                    <span className="absolute -bottom-5 left-0 whitespace-nowrap text-[10px] text-muted">
                      {index % Math.max(1, Math.ceil(values.length / 6)) === 0 ? day.date.slice(5) : ""}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
          <div className="mt-6 flex flex-wrap gap-4 pl-12 text-xs text-muted">
            <span>
              <span className="mr-1.5 inline-block h-2 w-2 rounded-sm bg-[#16806a]" />
              Verified cash
            </span>
            <span>
              <span className="mr-1.5 inline-block h-2 w-2 rounded-sm bg-[#d29a4b]" />
              Completed refunds
            </span>
            <span>{selected}</span>
          </div>
        </>
      )}
    </Card>
  );
}
function ActivityBars({ days }: { days: ActivityDay[] }) {
  const buckets = activityBuckets(days);
  const maximum = Math.max(1, ...buckets.map((bucket) => bucket.orders));
  return (
    <Card className="p-5">
      <h2 className="text-base font-bold">Orders created</h2>
      <p className="mt-1 text-xs text-muted">Actual order count · selected period</p>
      <div className="mt-5 flex h-28 items-end gap-1 overflow-x-auto border-b border-line">
        {buckets.map((bucket) => (
          <div
            key={bucket.label}
            className="flex min-w-2 flex-1 flex-col justify-end"
            title={`${bucket.label}: ${bucket.orders} orders`}
          >
            <span className="sr-only">
              {bucket.label}: {bucket.orders}
            </span>
            <span
              aria-hidden="true"
              className="rounded-t bg-[#195b7e]"
              style={{ height: `${Math.max(bucket.orders ? 6 : 2, (bucket.orders / maximum) * 100)}px` }}
            />
          </div>
        ))}
      </div>
      <p className="mt-2 text-xs text-muted">
        {days[0]?.date ?? "—"} to {days.at(-1)?.date ?? "—"} · maximum {maximum} orders per displayed bucket
      </p>
    </Card>
  );
}
export default function DashboardPage() {
  const allowed = useAllowed("dashboard.read");
  const financialAllowed = useAllowed("financial_reports.read");
  const ordersAllowed = useAllowed("orders.read");
  const batchesAllowed = useAllowed("batches.read");
  const campaignsAllowed = useAllowed("moq_campaigns.read");
  const canCreateOrders = useAllowed("orders.create");
  const canCreateProducts = useAllowed("products.create");
  const canCreateBatches = useAllowed("batches.create");
  const [preset, setPreset] = useState<RangePreset>("thirty");
  const [draftStart, setDraftStart] = useState(() => presetRange("thirty").start);
  const [draftEnd, setDraftEnd] = useState(() => presetRange("thirty").end);
  const [range, setRange] = useState(() => presetRange("thirty"));
  const [dateError, setDateError] = useState<string | null>(null);
  const dates = new URLSearchParams({ start_date: range.start, end_date: range.end });
  const suffix = `?${dates}`;
  const overview = useResource<Overview>(
    ["overview", suffix],
    allowed ? `/admin/dashboard/overview${suffix}` : null,
  );
  const activity = useResource<ActivitySeries>(
    ["activity", suffix],
    allowed ? `/admin/dashboard/activity-series${suffix}` : null,
  );
  const cash = useResource<CashSeries>(
    ["cash", suffix],
    financialAllowed ? `/admin/dashboard/cash-series${suffix}` : null,
  );
  const financial = useResource<FinancialReport>(
    ["financial", suffix],
    financialAllowed ? `/admin/reports/financial${suffix}` : null,
  );
  const recent = useResource<Page<RecentOrder>>(
    ["recent-orders"],
    ordersAllowed ? "/admin/orders?limit=5&offset=0" : null,
  );
  const batches = useResource<Batch[]>(["batches"], batchesAllowed ? "/admin/batches" : null);
  const campaigns = useResource<Campaign[]>(["campaigns"], campaignsAllowed ? "/admin/moq-campaigns" : null);
  function applyDates() {
    if (draftStart && draftEnd && draftStart > draftEnd) {
      setDateError("Start date must be on or before end date.");
      return;
    }
    if ((draftStart && !draftEnd) || (!draftStart && draftEnd)) {
      setDateError("Choose both dates or leave both empty.");
      return;
    }
    setDateError(null);
    setRange({ start: draftStart, end: draftEnd });
  }
  function choosePreset(value: RangePreset) {
    setPreset(value);
    if (value === "custom") return;
    const selected = presetRange(value);
    setDraftStart(selected.start);
    setDraftEnd(selected.end);
    setRange(selected);
    setDateError(null);
  }
  if (!allowed) return <Card role="alert">You do not have permission to view the dashboard.</Card>;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Dashboard</h1>
          <p className="mt-1 text-sm text-muted">
            Orders and cash for {range.start} to {range.end} · Africa/Lagos
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <label className="text-xs font-medium text-muted">
            Period
            <select
              aria-label="Dashboard period"
              className="mt-1 block h-10 rounded-lg border border-line bg-white px-3 text-sm text-ink"
              value={preset}
              onChange={(event) => choosePreset(event.target.value as RangePreset)}
            >
              <option value="today">Today</option>
              <option value="seven">Last 7 days</option>
              <option value="thirty">Last 30 days</option>
              <option value="month">This month</option>
              <option value="custom">Custom range</option>
            </select>
          </label>
          {canCreateOrders && (
            <Button asChild>
              <Link href="/orders?create=1">
                <ShoppingCart size={16} /> Create order
              </Link>
            </Button>
          )}
        </div>
      </div>
      {preset === "custom" && (
        <Card className="flex flex-wrap items-end gap-3 p-3">
          <label className="text-xs font-medium">
            From
            <Input type="date" value={draftStart} onChange={(event) => setDraftStart(event.target.value)} />
          </label>
          <label className="text-xs font-medium">
            To
            <Input type="date" value={draftEnd} onChange={(event) => setDraftEnd(event.target.value)} />
          </label>
          <Button onClick={applyDates}>Apply dates</Button>
          {dateError && (
            <p role="alert" className="text-sm text-red-700">
              {dateError}
            </p>
          )}
        </Card>
      )}
      {financialAllowed && (
        <QueryPanel query={financial}>
          {(data) => <FinancialSummary compact report={data} dates={dates.toString()} />}
        </QueryPanel>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <QueryPanel query={overview}>
          {(data) => (
            <>
              <Metric
                label="Orders created"
                href={ordersAllowed ? "/orders" + suffix : undefined}
                value={data.orders.total_orders}
                note={data.previous_orders + " previous period · " + data.customers + " customers now"}
                icon={ShoppingCart}
              />
              <Metric
                label="Ready for collection"
                href={ordersAllowed ? "/orders?status=ready&method=pickup" : undefined}
                value={data.orders_awaiting_collection}
                note="Current pickup orders"
                icon={PackageCheck}
                tone="text-emerald-700"
              />
            </>
          )}
        </QueryPanel>
      </div>
      {ordersAllowed && overview.data && (
        <div className="flex flex-wrap gap-2">
          {overview.data.orders.groups.map((g) => (
            <Link
              key={g.status + g.currency}
              className="rounded-lg border bg-white px-3 py-2 text-sm capitalize hover:border-brand"
              href={"/orders" + suffix + "&status=" + g.status}
            >
              {g.status.replaceAll("_", " ")} <strong>{g.count}</strong>
            </Link>
          ))}
        </div>
      )}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(280px,1fr)]">
        <div className="space-y-4">
          {financialAllowed && (
            <QueryPanel query={cash}>{(series) => <CashChart series={series} />}</QueryPanel>
          )}
          <QueryPanel query={activity}>{(series) => <ActivityBars days={series.days} />}</QueryPanel>
        </div>
        <QueryPanel query={overview}>
          {(data) => (
            <div className="space-y-4">
              <Card className="h-fit p-5">
                <div className="flex items-center gap-2">
                  <CircleAlert size={19} className="text-amber-700" />
                  <h2 className="text-base font-bold">Needs attention</h2>
                </div>
                <div className="mt-4 space-y-2 text-sm">
                  {data.payment_reconciliation_count > 0 && (
                    <Link
                      className="flex justify-between gap-2 rounded-lg bg-amber-50 p-3 text-amber-900"
                      href="/payments?review=true"
                    >
                      <span>Payments needing review</span>
                      <strong>{data.payment_reconciliation_count} →</strong>
                    </Link>
                  )}
                  {data.pending_refund_approvals > 0 && (
                    <Link
                      className="flex justify-between gap-2 rounded-lg bg-amber-50 p-3 text-amber-900"
                      href="/admin/refunds"
                    >
                      <span>Refund approvals pending</span>
                      <strong>{data.pending_refund_approvals} →</strong>
                    </Link>
                  )}
                  {data.pending_pricing_approvals > 0 && (
                    <Link
                      className="flex justify-between gap-2 rounded-lg bg-amber-50 p-3 text-amber-900"
                      href="/pricing"
                    >
                      <span>Prices awaiting approval</span>
                      <strong>{data.pending_pricing_approvals} →</strong>
                    </Link>
                  )}
                  {data.notifications_needing_review > 0 && (
                    <Link
                      className="flex justify-between gap-2 rounded-lg bg-amber-50 p-3 text-amber-900"
                      href="/notifications"
                    >
                      <span>Notifications needing review</span>
                      <strong>{data.notifications_needing_review} →</strong>
                    </Link>
                  )}
                  {data.batches_closing_soon > 0 && (
                    <Link
                      className="flex justify-between gap-2 rounded-lg bg-sky-50 p-3 text-sky-900"
                      href="/procurement"
                    >
                      <span>Batches closing within 48 hours</span>
                      <strong>{data.batches_closing_soon} →</strong>
                    </Link>
                  )}
                  {data.active_refund_obligation_count > 0 && (
                    <Link
                      className="flex justify-between gap-2 rounded-lg bg-amber-50 p-3 text-amber-900"
                      href="/admin/refunds"
                    >
                      <span>Refund obligations</span>
                      <strong>{data.active_refund_obligation_count} →</strong>
                    </Link>
                  )}
                  {data.out_of_stock_variants > 0 && (
                    <Link
                      className="flex justify-between gap-2 rounded-lg bg-red-50 p-3 text-red-800"
                      href="/inventory"
                    >
                      <span>Stock variants out of stock</span>
                      <strong>{data.out_of_stock_variants} →</strong>
                    </Link>
                  )}
                  {(data.procurement.campaigns_by_status.unsuccessful ?? 0) > 0 && (
                    <Link
                      className="flex justify-between gap-2 rounded-lg bg-amber-50 p-3 text-amber-900"
                      href="/procurement"
                    >
                      <span>Unsuccessful MOQ campaigns</span>
                      <strong>{data.procurement.campaigns_by_status.unsuccessful} →</strong>
                    </Link>
                  )}
                  {data.payment_reconciliation_count +
                    data.active_refund_obligation_count +
                    data.pending_refund_approvals +
                    data.pending_pricing_approvals +
                    data.notifications_needing_review +
                    data.batches_closing_soon +
                    data.out_of_stock_variants +
                    (data.procurement.campaigns_by_status.unsuccessful ?? 0) ===
                    0 && (
                    <p className="flex items-center gap-2 rounded-lg bg-emerald-50 p-3 text-emerald-800">
                      <CircleCheck size={18} /> No flagged operational exceptions.
                    </p>
                  )}
                </div>
                <div className="mt-5 border-t border-line pt-4">
                  <p className="text-xs font-semibold uppercase tracking-wide text-muted">Quick actions</p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {canCreateProducts && (
                      <Button variant="outline" asChild>
                        <Link href="/products/new">Add product</Link>
                      </Button>
                    )}
                    {canCreateBatches && (
                      <Button variant="outline" asChild>
                        <Link href="/procurement">Create batch</Link>
                      </Button>
                    )}
                    <Button variant="outline" asChild>
                      <Link href="/reports">Reports</Link>
                    </Button>
                  </div>
                </div>
              </Card>
              <Card className="space-y-3 p-4 text-sm">
                <h2 className="font-bold">Top variants · confirmed sales</h2>
                {data.top_variants.map((i) => (
                  <Link
                    key={i.sku + i.product_name}
                    className="flex justify-between gap-3 border-t pt-2 hover:underline"
                    href={
                      "/orders" +
                      suffix +
                      "&variant_id=" +
                      i.variant_id +
                      "&sales=true&product=" +
                      encodeURIComponent(i.sku)
                    }
                  >
                    <span>
                      {i.product_name} · {i.variant_name}
                    </span>
                    <strong>{i.units}</strong>
                  </Link>
                ))}
                {!data.top_variants.length && <p>No confirmed sales this period.</p>}
                <Link className="block border-t pt-3 font-semibold text-brand" href="/inventory">
                  {data.incoming_stock_units} incoming units · {data.out_of_stock_variants} out of stock
                </Link>
              </Card>
            </div>
          )}
        </QueryPanel>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        {batchesAllowed && (
          <Card className="p-5">
            <div className="flex items-center justify-between">
              <h2 className="font-bold">Active batches</h2>
              <Link className="text-sm font-semibold text-brand" href="/procurement">
                View all <ArrowRight size={14} className="inline" />
              </Link>
            </div>
            <QueryPanel query={batches} empty="No batches yet.">
              {(rows) => (
                <div className="mt-3 space-y-2">
                  {rows
                    .filter((row) => ["open", "closed", "procured", "in_transit"].includes(row.status))
                    .slice(0, 4)
                    .map((row) => (
                      <div
                        key={row.id}
                        className="flex items-center justify-between gap-3 border-t border-line pt-2 text-sm"
                      >
                        <div>
                          <Link className="font-bold text-brand" href={"/procurement?batch=" + row.id}>
                            {row.name}
                          </Link>
                          <p className="text-xs text-muted">
                            {row.reference} · {row.shipping_method} · closes{" "}
                            <DateText value={row.closes_at} />
                          </p>
                        </div>
                        <Status value={row.status} />
                      </div>
                    ))}
                </div>
              )}
            </QueryPanel>
          </Card>
        )}
        {campaignsAllowed && (
          <Card className="p-5">
            <div className="flex items-center justify-between">
              <h2 className="font-bold">MOQ campaigns</h2>
              <Link className="text-sm font-semibold text-brand" href="/procurement">
                View all <ArrowRight size={14} className="inline" />
              </Link>
            </div>
            <QueryPanel query={campaigns} empty="No campaigns yet.">
              {(rows) => (
                <div className="mt-3 space-y-2">
                  {rows
                    .filter((row) => row.status === "open")
                    .slice(0, 4)
                    .map((row) => (
                      <div key={row.id} className="border-t border-line pt-2 text-sm">
                        <div className="flex justify-between gap-3">
                          <Link className="font-bold text-brand" href={"/procurement?campaign=" + row.id}>
                            {row.name}
                          </Link>
                          <Status value={row.status} />
                        </div>
                        <p className="mt-1 text-xs text-muted">
                          {row.qualification_mode === "pooled"
                            ? `${row.qualified_quantity} qualified units toward ${row.min_quantity}`
                            : `Single-order minimum ${row.min_quantity}; largest qualified order ${row.largest_qualified_order_units ?? 0}`}
                        </p>
                      </div>
                    ))}
                </div>
              )}
            </QueryPanel>
          </Card>
        )}
      </div>
      {ordersAllowed && (
        <Card className="p-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-base font-bold">Recent orders</h2>
            <Link className="text-sm font-semibold text-brand" href="/orders">
              View all →
            </Link>
          </div>
          <QueryPanel query={recent} empty="No recent orders.">
            {(page) => (
              <DataTable
                rows={page.items}
                columns={[
                  {
                    accessorKey: "reference",
                    header: "Reference",
                    cell: ({ row }) => (
                      <Link className="text-brand underline" href={`/orders?id=${row.original.id}`}>
                        {row.original.reference.slice(0, 12)}…
                      </Link>
                    ),
                  },
                  { accessorKey: "customer_name", header: "Customer" },
                  {
                    accessorKey: "purchase_type",
                    header: "Type",
                    cell: ({ row }) =>
                      row.original.purchase_type === "in_stock"
                        ? "Stock"
                        : row.original.purchase_type === "moq"
                          ? "MOQ"
                          : "Preorder",
                  },
                  {
                    accessorKey: "total_amount",
                    header: "Total",
                    cell: ({ row }) => (
                      <Money value={row.original.total_amount} currency={row.original.currency} />
                    ),
                  },
                  {
                    accessorKey: "paid_amount",
                    header: "Accepted credit",
                    cell: ({ row }) => (
                      <Money value={row.original.paid_amount} currency={row.original.currency} />
                    ),
                  },
                  {
                    accessorKey: "status",
                    header: "Fulfilment",
                    cell: ({ row }) => <Status value={row.original.status} />,
                  },
                  {
                    accessorKey: "created_at",
                    header: "Created",
                    cell: ({ row }) => <DateText value={row.original.created_at} />,
                  },
                ]}
              />
            )}
          </QueryPanel>
        </Card>
      )}
    </div>
  );
}
