"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api/client";
import {
  DataTable,
  ErrorNotice,
  FormField,
  Money,
  QueryPanel,
  SectionHeading,
  Tabs,
  useAllowed,
  useResource,
} from "./shared";
import { presetRange, type RangePreset } from "./date-range";

interface OrdersReport {
  groups: { status: string; currency: string; count: number; order_value: string }[];
  total_orders: number;
}
import { FinancialSummary, type FinancialReport } from "./financial";
interface ProcurementReport {
  batches_by_status: Record<string, number>;
  campaigns_by_status: Record<string, number>;
  finalized_quantity: number;
  received_quantity: number;
}
interface BatchOption {
  id: string;
  reference: string;
  name: string;
}
const orderStatuses = [
  "pending",
  "confirmed",
  "procured",
  "in_transit",
  "ready",
  "completed",
  "cancelled",
  "expired",
  "awaiting_moq_resolution",
  "rolled_over",
];
const label = (key: string) => key.replaceAll("_", " ");
const metricDescriptions: Record<string, string> = {
  verified_cash_received: "Provider-confirmed money received during this period.",
  accepted_applied_payments: "Verified payment credit applied to orders during this period.",
  completed_refunds: "Refunds confirmed as completed during this period.",
  unresolved_reconciliation_amounts: "Received money still needing payment review.",
  rollover_credit: "Credit moved between orders; this is not new cash.",
  orders_created_value: "Value of original orders created in this period.",
  active_refund_obligations: "Refund amounts still owed now.",
  unfulfilled_order_value: "Current value of active orders awaiting fulfilment.",
  collectible_balances: "Current amount still owed on eligible active orders.",
};
export function validDateRange(start: string, end: string) {
  if (!start || !end) return false;
  const days = Math.round((Date.parse(`${end}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) / 86400000) + 1;
  return Number.isFinite(days) && days >= 1 && days <= 366;
}
export function reportDates(start: string, end: string) {
  const params = new URLSearchParams();
  if (start) params.set("start_date", start);
  if (end) params.set("end_date", end);
  return params;
}

import { useSearchParams } from "next/navigation";
export function ReportsPage() {
  const paramsFromLink = useSearchParams();
  const detailedOrders = useAllowed("orders.read");
  const ordersAllowed = useAllowed("reports.orders.read"),
    financeAllowed = useAllowed("financial_reports.read"),
    procurementAllowed = useAllowed("reports.procurement.read");
  const available = [
    ...(ordersAllowed ? ["Orders"] : []),
    ...(financeAllowed ? ["Financial"] : []),
    ...(procurementAllowed ? ["Procurement"] : []),
  ];
  const [tab, setTab] = useState(paramsFromLink.get("tab") ?? available[0] ?? "Orders");
  const [initial] = useState(() => ({
    start: paramsFromLink.get("start_date") ?? presetRange("thirty").start,
    end: paramsFromLink.get("end_date") ?? presetRange("thirty").end,
  }));
  const [preset, setPreset] = useState<RangePreset>(paramsFromLink.has("start_date") ? "custom" : "thirty");
  const [start, setStart] = useState(initial.start);
  const [end, setEnd] = useState(initial.end);
  const [status, setStatus] = useState("");
  const [batch, setBatch] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);
  const activeTab = available.includes(tab) ? tab : (available[0] ?? "Orders");
  const canReadBatches = useAllowed("batches.read");
  const batches = useResource<BatchOption[]>(["report-batches"], canReadBatches ? "/admin/batches" : null);
  function choosePreset(next: RangePreset) {
    setPreset(next);
    if (next !== "custom") {
      const range = presetRange(next);
      setStart(range.start);
      setEnd(range.end);
    }
  }
  function resetFilters() {
    const range = presetRange("thirty");
    setPreset("thirty");
    setStart(range.start);
    setEnd(range.end);
    setStatus("");
    setBatch("");
    setError(null);
  }
  const valid = validDateRange(start, end);
  const dates = reportDates(start, end);
  const orderParams = new URLSearchParams(dates);
  if (status) orderParams.set("status", status);
  if (batch) orderParams.set("batch_id", batch);
  const orders = useResource<OrdersReport>(
    ["report-orders", orderParams.toString()],
    ordersAllowed && activeTab === "Orders" && valid ? `/admin/reports/orders?${orderParams}` : null,
  );
  const financial = useResource<FinancialReport>(
    ["report-financial", dates.toString()],
    financeAllowed && activeTab === "Financial" && valid ? `/admin/reports/financial?${dates}` : null,
  );
  const procurement = useResource<ProcurementReport>(
    ["report-procurement", batch],
    procurementAllowed && activeTab === "Procurement"
      ? `/admin/reports/procurement${batch ? `?batch_id=${encodeURIComponent(batch)}` : ""}`
      : null,
  );
  async function download(format: "csv" | "xlsx") {
    const section = activeTab === "Orders" ? "orders" : "financial";
    const params = activeTab === "Orders" ? orderParams : dates;
    if (section === "orders" && detailedOrders && start && end) params.set("view", "orders");
    setError(null);
    setDownloading(true);
    try {
      const blob = await api.download(
        `/admin/reports/${section}/export${format === "xlsx" ? ".xlsx" : ""}?${params}`,
      );
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `${section}.${format}`;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) {
      setError(
        failure instanceof ApiError
          ? `${failure.message}${failure.requestId ? ` (request ${failure.requestId})` : ""}`
          : "Download failed.",
      );
    } finally {
      setDownloading(false);
    }
  }
  if (!available.length) return <Card role="alert">Report access is unavailable.</Card>;
  return (
    <div className="space-y-5">
      <SectionHeading
        title="Reports"
        description="Africa/Lagos calendar dates. Period activity and current outstanding balances are shown separately."
      />
      <Tabs items={available} current={activeTab} onChange={setTab} />
      <Card className="space-y-3">
        <div className="flex flex-wrap items-end gap-3">
          {activeTab !== "Procurement" && (
            <>
              <FormField label="Date range">
                <select
                  className="rounded-lg border border-line p-2.5"
                  value={preset}
                  onChange={(event) => choosePreset(event.target.value as RangePreset)}
                >
                  <option value="today">Today</option>
                  <option value="seven">Last 7 days</option>
                  <option value="thirty">Last 30 days</option>
                  <option value="month">This month</option>
                  <option value="custom">Custom</option>
                </select>
              </FormField>
              <FormField label="Start date">
                <Input
                  type="date"
                  value={start}
                  onChange={(event) => {
                    setPreset("custom");
                    setStart(event.target.value);
                  }}
                />
              </FormField>
              <FormField label="End date">
                <Input
                  type="date"
                  value={end}
                  onChange={(event) => {
                    setPreset("custom");
                    setEnd(event.target.value);
                  }}
                />
              </FormField>
            </>
          )}
          {activeTab === "Orders" && (
            <FormField label="Order status">
              <select
                className="rounded-lg border border-line p-2.5"
                value={status}
                onChange={(event) => setStatus(event.target.value)}
              >
                <option value="">All statuses</option>
                {orderStatuses.map((value) => (
                  <option key={value} value={value}>
                    {label(value)}
                  </option>
                ))}
              </select>
            </FormField>
          )}
          {activeTab !== "Financial" && canReadBatches && (
            <FormField label="Batch">
              <select
                className="max-w-xs rounded-lg border border-line p-2.5"
                value={batch}
                onChange={(event) => setBatch(event.target.value)}
              >
                <option value="">All batches</option>
                {batches.data?.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.reference} · {option.name}
                  </option>
                ))}
              </select>
            </FormField>
          )}
          {activeTab !== "Financial" && !canReadBatches && batch && (
            <p className="text-sm text-muted">Batch filter: {batch}</p>
          )}
          {activeTab !== "Procurement" && (
            <div className="flex gap-2">
              <Button disabled={!valid || downloading} variant="outline" onClick={() => void download("csv")}>
                CSV
              </Button>
              <Button
                disabled={!valid || downloading}
                variant="outline"
                onClick={() => void download("xlsx")}
              >
                XLSX
              </Button>
            </div>
          )}
          <Button variant="outline" onClick={resetFilters}>
            Reset filters
          </Button>
        </div>
        <p className="text-xs text-muted">
          {activeTab === "Procurement"
            ? "Current procurement snapshot"
            : valid
              ? `${start} to ${end}, inclusive · Africa/Lagos`
              : "Choose 1 to 366 calendar days."}
          {status && activeTab === "Orders" ? ` · ${label(status)}` : ""}
          {batch && activeTab !== "Financial"
            ? ` · ${batches.data?.find((option) => option.id === batch)?.reference ?? "Selected batch"}`
            : ""}
        </p>
      </Card>
      {activeTab !== "Procurement" && !valid && (
        <p role="alert" className="text-sm text-red-700">
          Choose a valid date range of 1 to 366 calendar days.
        </p>
      )}
      <ErrorNotice error={error} />
      {activeTab === "Orders" && valid && (
        <QueryPanel query={orders}>
          {(data) => (
            <div className="space-y-3">
              <Card>
                <p className="text-sm text-muted">Orders created in period</p>
                <p className="text-2xl font-bold">{data.total_orders}</p>
              </Card>
              {data.groups.length ? (
                <DataTable
                  rows={data.groups}
                  columns={[
                    { accessorKey: "status", header: "Status" },
                    { accessorKey: "currency", header: "Currency" },
                    { accessorKey: "count", header: "Orders" },
                    {
                      accessorKey: "order_value",
                      header: "Order value",
                      cell: ({ row }) => (
                        <Money value={row.original.order_value} currency={row.original.currency} />
                      ),
                    },
                  ]}
                />
              ) : (
                <Card>No orders in this period.</Card>
              )}
            </div>
          )}
        </QueryPanel>
      )}
      {activeTab === "Financial" && valid && (
        <QueryPanel query={financial}>
          {(data) => <FinancialSummary report={data} dates={dates.toString()} />}
        </QueryPanel>
      )}
      {activeTab === "Procurement" && (
        <QueryPanel query={procurement}>
          {(data) => (
            <div className="grid gap-4 md:grid-cols-2">
              <Card>
                <h3 className="font-semibold">Batches by status</h3>
                <Counts values={data.batches_by_status} />
              </Card>
              <Card>
                <h3 className="font-semibold">Campaigns by status</h3>
                <Counts values={data.campaigns_by_status} />
              </Card>
              <Card>
                <h3 className="font-semibold">Finalized quantity</h3>
                <p>{data.finalized_quantity}</p>
              </Card>
              <Card>
                <h3 className="font-semibold">Received quantity</h3>
                <p>{data.received_quantity}</p>
              </Card>
            </div>
          )}
        </QueryPanel>
      )}
    </div>
  );
}
function Counts({ values }: { values: Record<string, number> }) {
  return (
    <dl className="mt-3 space-y-2 text-sm">
      {Object.entries(values).length ? (
        Object.entries(values).map(([key, value]) => (
          <div key={key} className="flex justify-between">
            <dt className="capitalize">{label(key)}</dt>
            <dd>{value}</dd>
          </div>
        ))
      ) : (
        <p className="text-muted">No data.</p>
      )}
    </dl>
  );
}
export function MetricSection({
  title,
  metrics,
}: {
  title: string;
  metrics: Record<string, Record<string, string>>;
}) {
  return (
    <Card>
      <h3 className="font-semibold">{title}</h3>
      <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {Object.entries(metrics).map(([metric, amounts]) => (
          <div key={metric} className="rounded-lg border border-line p-3">
            <p className="text-sm capitalize text-muted">{label(metric)}</p>
            {metricDescriptions[metric] && (
              <p className="mb-2 text-xs text-muted">{metricDescriptions[metric]}</p>
            )}
            {Object.entries(amounts).length ? (
              Object.entries(amounts).map(([currency, amount]) => (
                <p key={currency} className="font-semibold">
                  <Money value={amount} currency={currency} />
                </p>
              ))
            ) : (
              <p className="text-muted">No amount</p>
            )}
          </div>
        ))}
      </div>
    </Card>
  );
}
