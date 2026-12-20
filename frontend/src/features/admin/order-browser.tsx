"use client";
import Link from "next/link";
import { useState } from "react";
import { api, ApiError } from "@/lib/api/client";
import { Button } from "@/components/ui/button";
import { DateText, Money, Pager, QueryPanel, Status, useAllowed, useResource, type Page } from "./shared";

type Row = {
  id: string;
  reference: string;
  customer_name: string;
  status: string;
  purchase_type: string;
  batch: string;
  campaign: string;
  shipping_method: string;
  paid_amount: string;
  outstanding_balance: string;
  total_amount: string;
  currency: string;
  payment_state: string;
  fulfilment_method: string;
  created_at: string;
  procurement_qualified_at: string | null;
  lines: { variant_id: string; sku: string; quantity: number; product_name: string; variant_name: string }[];
};
type Group = { key: string | null; label: string | null; orders: number; units: number };
type Results<T> = Page<T> & { counts: Record<string, number> };
type Filters = Record<string, string>;
const queues = {
  all: "All",
  pending: "Awaiting payment",
  verifying: "Verifying",
  review: "Payment review",
  confirmed: "Confirmed",
  processing: "Processing",
  ready: "Ready",
  completed: "Completed",
  closed: "Closed",
};
const groups = {
  customer_id: "Customer",
  variant_id: "Product & variant",
  batch_id: "Batch",
  campaign_id: "Campaign",
  purchase_type: "Order type",
  shipping: "Shipping",
};
const views = {
  orders: "Customer orders",
  items: "Order items",
  products: "Product totals",
  payments: "Payment summary",
  fulfilment: "Fulfilment list",
};
const labels = (s: string) => s.replaceAll("_", " ").replace(/^moq$/, "Group buy");
const field = "min-w-0 rounded-lg border border-line bg-white px-3 py-2 text-sm";

function ExportOrders({ params }: { params: URLSearchParams }) {
  const [view, setView] = useState("orders"),
    [busy, setBusy] = useState(false),
    [error, report] = useState("");
  async function download(format: string) {
    setBusy(true);
    report("");
    try {
      const query = new URLSearchParams(params);
      query.set("view", view);
      const file = await api.download(
        "/admin/reports/orders/export" + (format === "xlsx" ? ".xlsx" : "") + "?" + query,
      );
      const a = document.createElement("a");
      a.href = URL.createObjectURL(file);
      a.download = "orders-" + view + "." + format;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    } catch (e) {
      report(e instanceof ApiError ? e.message : "Could not download orders. Try a smaller date range.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <select
        className={field}
        aria-label="CSV view and first Excel sheet"
        value={view}
        onChange={(e) => setView(e.target.value)}
      >
        {Object.entries(views).map(([k, v]) => (
          <option key={k} value={k}>
            {v}
          </option>
        ))}
      </select>
      <Button variant="outline" disabled={busy} onClick={() => void download("csv")}>
        Export CSV
      </Button>
      <Button disabled={busy} onClick={() => void download("xlsx")}>
        Excel · 5 sheets
      </Button>
      {error && <span role="alert">{error}</span>}
    </div>
  );
}

export function nextStep(status: string, payment: string, type: string) {
  if (payment === "Review required") return "Review payment before proceeding";
  if (payment === "Verifying") return "Wait for provider verification";
  if (status === "pending") return "Awaiting first payment";
  if (status === "ready") return payment === "Paid" ? "Confirm handover" : "Collect balance before handover";
  if (status === "confirmed" && type === "in_stock") return "Prepare goods and mark ready";
  if (status === "awaiting_moq_resolution") return "Review refund or rollover";
  if (["confirmed", "procured", "in_transit"].includes(status)) return "Check batch and arrival receipts";
  return labels(status);
}
function Rows({
  rows,
  onSelect,
  variant,
}: {
  rows: Row[];
  onSelect?: (id: string) => void;
  variant?: string;
}) {
  return (
    <div className="overflow-x-auto rounded-xl border bg-white">
      <table className="w-full text-left text-sm">
        <thead className="bg-canvas text-xs text-muted">
          <tr>
            {["Customer / order", "Items", "Payment", "Order value", "Fulfilment", "Next action"].map((v) => (
              <th className="p-3" key={v}>
                {v}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const closed = ["cancelled", "expired", "rolled_over"].includes(r.status);
            const ref = <span className="block break-all text-xs text-brand underline">{r.reference}</span>;
            return (
              <tr key={r.id} className="border-t align-top hover:bg-slate-50 [&>td]:p-3">
                <td className="min-w-40">
                  <strong>{r.customer_name}</strong>
                  {onSelect ? (
                    <button className="block text-left" onClick={() => onSelect(r.id)}>
                      {ref}
                    </button>
                  ) : (
                    <Link href={"/orders?id=" + r.id}>{ref}</Link>
                  )}
                  <DateText value={r.created_at} />
                </td>
                <td className="min-w-48">
                  {r.lines.map((i, n) => (
                    <div key={n} className={variant === i.variant_id ? "font-bold text-brand" : ""}>
                      {i.quantity} × {i.product_name} · {i.variant_name}
                      <span className="block text-xs text-muted">{i.sku}</span>
                    </div>
                  ))}
                  <small className="capitalize">
                    {[labels(r.purchase_type), r.batch, r.shipping_method, r.campaign]
                      .filter(Boolean)
                      .join(" · ")}
                  </small>
                </td>
                <td>
                  <Status value={r.payment_state} />
                  <div className="mt-1 whitespace-nowrap">
                    <Money value={r.paid_amount} currency={r.currency} /> credited
                  </div>
                </td>
                <td className="whitespace-nowrap">
                  <strong>
                    <Money value={r.total_amount} currency={r.currency} />
                  </strong>
                  {!closed && (
                    <small className="block">
                      Balance <Money value={r.outstanding_balance} currency={r.currency} />
                    </small>
                  )}
                </td>
                <td>
                  <Status value={r.status} />
                  <div className="capitalize">{r.fulfilment_method}</div>
                  {r.procurement_qualified_at && <small>Qualified for purchase</small>}
                </td>
                <td className="min-w-36">
                  {onSelect ? (
                    <button
                      className="text-left font-semibold text-brand underline"
                      onClick={() => onSelect(r.id)}
                    >
                      {nextStep(r.status, r.payment_state, r.purchase_type)}
                    </button>
                  ) : (
                    <Link className="text-brand underline" href={"/orders?id=" + r.id}>
                      {nextStep(r.status, r.payment_state, r.purchase_type)}
                    </Link>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
function GroupOrders({ params, onSelect }: { params: URLSearchParams; onSelect?: (id: string) => void }) {
  const [page, set] = useState(0);
  const path = "/admin/orders?" + params + "&offset=" + page;
  const orders = useResource<Results<Row>>(["group-orders", path], path);
  return (
    <QueryPanel query={orders}>
      {(data) => (
        <>
          <Rows rows={data.items} onSelect={onSelect} variant={params.get("variant_id") ?? undefined} />
          <Pager page={data} onChange={set} />
        </>
      )}
    </QueryPanel>
  );
}
function Expand({
  item,
  group,
  params,
  onSelect,
}: {
  item: Group;
  group: string;
  params: URLSearchParams;
  onSelect?: (id: string) => void;
}) {
  const [open, set] = useState(false);
  const canExport = useAllowed("reports.orders.read");
  const sub = new URLSearchParams(params);
  if (item.key) sub.set(group, item.key);
  else if (group === "campaign_id") sub.set("without_campaign", "true");
  else sub.set("purchase_type", "in_stock");
  return (
    <details className="rounded-xl border bg-white p-3" onToggle={(e) => set(e.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold capitalize">
        {labels(item.label ?? (group === "campaign_id" ? "No campaign" : "In stock"))}
        <span className="ml-3 text-xs font-normal text-muted">
          {item.orders} orders · {item.units} units
        </span>
      </summary>
      {open && canExport && (
        <div className="my-3">
          <ExportOrders params={sub} />
        </div>
      )}
      {open && <GroupOrders params={sub} onSelect={onSelect} />}
    </details>
  );
}
export function OrderBrowser({
  initial = {},
  scope = {},
  onSelect,
}: {
  initial?: Filters;
  scope?: Filters;
  onSelect?: (id: string) => void;
}) {
  const [filter, set] = useState<Filters>(initial),
    [group, groupBy] = useState(""),
    [offset, page] = useState(0);
  const allowed = useAllowed("orders.read"),
    canExport = useAllowed("reports.orders.read"),
    batches = useAllowed("batches.read"),
    campaigns = useAllowed("moq_campaigns.read");
  const batchList = useResource<{ id: string; name: string }[]>(
    ["batches"],
    batches ? "/admin/batches" : null,
  );
  const campaignList = useResource<{ id: string; name: string }[]>(
    ["campaigns"],
    campaigns ? "/admin/moq-campaigns" : null,
  );
  const params = new URLSearchParams(Object.entries({ ...filter, ...scope }).filter(([, v]) => v));
  const path = "/admin/orders?" + params + "&offset=" + offset + (group ? "&group_by=" + group : "");
  const query = useResource<Results<Row | Group>>(["orders", path], allowed ? path : null);
  function change(k: string, v: string) {
    page(0);
    if (k === group) groupBy("");
    const next = { ...filter, [k]: v };
    if (k === "product") delete next.variant_id;
    set(next);
  }
  function select(k: string, name: string, values: string[] | { name: string; id: string }[]) {
    return (
      !scope[k] && (
        <select
          className={field}
          aria-label={name}
          value={filter[k] || ""}
          onChange={(e) => change(k, e.target.value)}
        >
          <option value="">All {name}</option>
          {values.map((v) =>
            typeof v === "string" ? (
              <option key={v} value={v}>
                {labels(v)}
              </option>
            ) : (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ),
          )}
        </select>
      )
    );
  }
  if (!allowed) return null;
  return (
    <div className="min-w-0 space-y-3">
      {filter.sales && (
        <p className="text-sm font-semibold">Confirmed sales only · Reset to include other orders</p>
      )}
      <div className="flex flex-wrap gap-1">
        {Object.entries(queues).map(([key, title]) => (
          <button
            key={key}
            className="rounded-lg border bg-white px-3 py-2 text-sm aria-pressed:bg-brand aria-pressed:text-white"
            aria-pressed={(filter.queue || "all") === key}
            onClick={() => change("queue", key === "all" ? "" : key)}
          >
            {title} <strong>{query.data?.counts?.[key] ?? (query.data ? 0 : "")}</strong>
          </button>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        {["search", "product"].map((k, i) => (
          <input
            key={k}
            type="search"
            aria-label={i ? "Product, variant or SKU" : "Customer or reference"}
            placeholder={i ? "Product, variant or SKU" : "Name, phone, email or reference"}
            value={filter[k] || ""}
            onChange={(e) => change(k, e.target.value)}
            className={field + " flex-1 basis-52"}
          />
        ))}
        <select
          className={field}
          aria-label="Group orders by"
          value={group}
          onChange={(e) => {
            page(0);
            groupBy(e.target.value);
          }}
        >
          <option value="">Ungrouped</option>
          {Object.entries(groups)
            .filter(([k]) => !scope[k] && !filter[k])
            .map(([k, v]) => (
              <option key={k} value={k}>
                Group by {v}
              </option>
            ))}
        </select>
        <Button
          variant="outline"
          onClick={() => {
            set({});
            page(0);
            groupBy("");
          }}
        >
          Reset
        </Button>
      </div>
      <details
        className="rounded-lg border bg-white p-3 text-sm"
        open={Object.keys(initial).length > 0 || undefined}
      >
        <summary className="cursor-pointer font-semibold">
          More filters ·{" "}
          {Object.entries(filter).filter(([k, v]) => v && !["queue", "search", "product"].includes(k)).length}{" "}
          active
        </summary>
        <div className="mt-3 flex flex-wrap items-end gap-2">
          {select("purchase_type", "order types", ["in_stock", "preorder", "moq"])}
          {select("status", "statuses", [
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
          ])}
          {select("payment_state", "payment states", [
            "Paid",
            "Part paid",
            "Unpaid",
            "Verifying",
            "Review required",
            "Closed",
          ])}
          {select("method", "methods", ["pickup", "delivery"])}
          {select("shipping", "shipping routes", ["air", "sea"])}
          {batches && select("batch_id", "batches", batchList.data ?? [])}
          {campaigns && select("campaign_id", "campaigns", campaignList.data ?? [])}
          {["start_date", "end_date"].map((k, i) => (
            <label key={k}>
              {i ? "To" : "From"} (WAT)
              <input
                type="date"
                className={field + " block"}
                value={filter[k] || ""}
                onChange={(e) => change(k, e.target.value)}
              />
            </label>
          ))}
        </div>
      </details>
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span>
          {query.data ? query.data.total + " " + (group ? "groups" : "orders") : ""} · All matching orders
          across pages
        </span>
        {canExport && <ExportOrders params={params} />}
      </div>
      <QueryPanel query={query} empty="No orders match these filters.">
        {(data) => (
          <>
            {group ? (
              (data.items as Group[]).map((i) => (
                <Expand key={path + i.key} item={i} group={group} params={params} onSelect={onSelect} />
              ))
            ) : (
              <Rows rows={data.items as Row[]} onSelect={onSelect} />
            )}
            <Pager page={data} onChange={page} />
          </>
        )}
      </QueryPanel>
    </div>
  );
}
