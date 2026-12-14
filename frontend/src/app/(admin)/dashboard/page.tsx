"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { SummaryCard } from "@/components/summary-card";
import { DataTable, DateText, Money, QueryPanel, SectionHeading, useAllowed, useResource, type Page } from "@/features/admin/shared";
import { api } from "@/lib/api/client";

interface Overview { orders: { total_orders: number }; procurement: { batches_by_status: Record<string, number> }; accepted_payment_count: number; active_refund_obligation_count: number; payment_reconciliation_count: number; orders_awaiting_collection: number; out_of_stock_variants: number }
interface Financial { period: { verified_cash_received: Record<string, string> }; current: { collectible_balances: Record<string, string> } }
interface RecentOrder { id: string; reference: string; status: string; customer_name: string; total_amount: string; created_at: string }
const activeStates = ["pending", "confirmed", "procured", "in_transit", "ready"];

export default function DashboardPage() {
  const allowed = useAllowed("dashboard.read");
  const financialAllowed = useAllowed("financial_reports.read");
  const ordersAllowed = useAllowed("orders.read");
  const [draftStart, setDraftStart] = useState("");
  const [draftEnd, setDraftEnd] = useState("");
  const [range, setRange] = useState({ start: "", end: "" });
  const [dateError, setDateError] = useState<string | null>(null);
  const dates = new URLSearchParams();
  if (range.start) dates.set("start_date", range.start);
  if (range.end) dates.set("end_date", range.end);
  const suffix = dates.size ? `?${dates}` : "";
  const overview = useResource<Overview>(["overview", suffix], allowed ? `/admin/dashboard/overview${suffix}` : null);
  const financial = useResource<Financial>(["financial", suffix], financialAllowed ? `/admin/reports/financial${suffix}` : null);
  const recent = useResource<Page<RecentOrder>>(["recent-orders"], ordersAllowed ? "/admin/orders?limit=5&offset=0" : null);
  const active = useQuery({ queryKey: ["admin", "active-orders"], enabled: ordersAllowed, queryFn: async () => {
    const pages = await Promise.all(activeStates.map(status => api.request<Page<RecentOrder>>(`/admin/orders?status=${status}&limit=1`)));
    return pages.reduce((sum, page) => sum + page.total, 0);
  } });
  function applyDates() {
    if (draftStart && draftEnd && draftStart > draftEnd) { setDateError("Start date must be on or before end date."); return; }
    if ((draftStart && !draftEnd) || (!draftStart && draftEnd)) { setDateError("Choose both dates or leave both empty."); return; }
    setDateError(null); setRange({ start: draftStart, end: draftEnd });
  }
  if (!allowed) return <Card role="alert">You do not have permission to view the dashboard.</Card>;
  return <div className="space-y-6"><SectionHeading title="Dashboard" description="Live operational counts from the backend." />
    <Card><div className="flex flex-wrap items-end gap-3"><label className="space-y-1 text-sm"><span>From</span><Input type="date" value={draftStart} onChange={event => setDraftStart(event.target.value)} /></label><label className="space-y-1 text-sm"><span>To</span><Input type="date" value={draftEnd} onChange={event => setDraftEnd(event.target.value)} /></label><Button onClick={applyDates}>Apply dates</Button><span className="text-xs text-muted">Default: last 30 Lagos calendar days</span></div>{dateError && <p role="alert" className="mt-2 text-sm text-red-700">{dateError}</p>}</Card>
    <QueryPanel query={overview}>{data => <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"><SummaryCard title="Orders created" value={String(data.orders.total_orders)} note="Selected period" /><SummaryCard title="Active orders" value={active.data === undefined ? "—" : String(active.data)} note="All active statuses" /><SummaryCard title="Ready for collection" value={String(data.orders_awaiting_collection)} note="Current pickup orders" /><SummaryCard title="Active refund obligations" value={String(data.active_refund_obligation_count)} note="Current cases" /><SummaryCard title="Active procurement batches" value={String(["open", "closed", "procured", "in_transit"].reduce((sum, state) => sum + (data.procurement.batches_by_status[state] ?? 0), 0))} note="Open through transit" /><SummaryCard title="Payments needing review" value={String(data.payment_reconciliation_count)} note="Operational exception" /><SummaryCard title="Out of stock variants" value={String(data.out_of_stock_variants)} note="Operational exception" /><SummaryCard title="Accepted payments" value={String(data.accepted_payment_count)} note="Selected period; count" /></div>}</QueryPanel>
    {financialAllowed && <QueryPanel query={financial}>{data => <div className="grid gap-4 sm:grid-cols-2"><Card><h3 className="font-semibold">Verified cash received</h3>{Object.entries(data.period.verified_cash_received).length ? Object.entries(data.period.verified_cash_received).map(([currency, value]) => <p key={currency} className="mt-2 text-xl font-bold"><Money value={value} currency={currency} /></p>) : <p className="mt-2 text-sm text-muted">No verified receipts in this period.</p>}</Card><Card><h3 className="font-semibold">Collectible balances</h3>{Object.entries(data.current.collectible_balances).length ? Object.entries(data.current.collectible_balances).map(([currency, value]) => <p key={currency} className="mt-2 text-xl font-bold"><Money value={value} currency={currency} /></p>) : <p className="mt-2 text-sm text-muted">No collectible balance.</p>}</Card></div>}</QueryPanel>}
    {ordersAllowed && <div className="space-y-3"><SectionHeading title="Recent orders" action={<Button variant="outline" asChild><Link href="/orders">View all</Link></Button>} /><QueryPanel query={recent} empty="No recent orders.">{page => <DataTable rows={page.items} columns={[{ accessorKey: "reference", header: "Reference", cell: ({ row }) => <Link className="text-brand underline" href={`/orders?id=${row.original.id}`}>{row.original.reference}</Link> }, { accessorKey: "customer_name", header: "Customer" }, { accessorKey: "status", header: "Status" }, { accessorKey: "total_amount", header: "Total", cell: ({ row }) => <Money value={row.original.total_amount} /> }, { accessorKey: "created_at", header: "Created", cell: ({ row }) => <DateText value={row.original.created_at} /> }]} />}</QueryPanel></div>}
  </div>;
}
