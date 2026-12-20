"use client";

import { BatchList, Duplicate, OfferDesk, History } from "./batch-tools";
import { OrderBrowser } from "./order-browser";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { api, ApiError } from "@/lib/api/client";
import { isoToLagosDateTime, lagosDateTimeToIso } from "./date-range";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  DataTable,
  DateText,
  ErrorNotice,
  FormActions,
  FormField,
  QueryPanel,
  SectionHeading,
  Status,
  Tabs,
  useAdminMutation,
  useAllowed,
  useResource,
} from "./shared";

export interface Batch {
  version: number;
  products: number;
  pricing: number;
  orders: number;
  id: string;
  reference: string;
  name: string;
  description: string | null;
  shipping_method: string;
  status: string;
  closes_at: string;
  estimated_arrival_at: string | null;
}
export interface Campaign {
  terms_locked?: boolean;
  version: number;
  id: string;
  batch_id: string;
  name: string;
  description: string | null;
  terms: string | null;
  min_quantity: number;
  qualification_mode: string;
  status: string;
  qualified_quantity?: number;
  largest_qualified_order_units?: number | null;
  threshold_met?: boolean;
}

interface BatchItem {
  variant_id: string;
  product_name: string;
  variant_name: string;
  sku: string;
  offer_id: string;
  quantity: number;
  received_quantity: number;
  shortage_quantity: number;
  requires_review: boolean;
}
interface BatchItems {
  items: BatchItem[];
  shipping_method: string;
  status: string;
}

interface SupplierItem {
  batch_id: string;
  batch_reference: string;
  batch_name: string;
  batch_status: string;
  shipping_method: string;
  product_id: string | null;
  product_name: string;
  variant_id: string;
  offer_id: string;
  campaign_id: string | null;
  variant_name: string;
  sku: string;
  campaign_name: string | null;
  qualification_mode: string | null;
  campaign_minimum: number | null;
  ordered_units: number;
  payment_qualified_units: number;
  pending_units: number;
  final_units: number | null;
  received_units: number | null;
}
interface SupplierSummary {
  items: SupplierItem[];
  total: number;
  totals: {
    products: number;
    variants: number;
    ordered_units: number;
    payment_qualified_units: number;
    pending_units: number;
    final_units: number;
    received_units: number;
  };
  as_of: string;
}

export function ProcurementPage() {
  const [tab, setTab] = useState(useSearchParams().get("campaign") ? "MOQ campaigns" : "Batches");
  const [below, setBelow] = useState(false);
  const [summaryBatch, setSummaryBatch] = useState("");
  return (
    <div className="space-y-6">
      <SectionHeading
        title="Procurement"
        description="Batch deadlines, supplier quantities, MOQ qualification and physical arrival."
      />
      <Tabs
        items={["Batches", "MOQ campaigns", "Procurement summary"]}
        current={tab}
        onChange={(t) => {
          setBelow(false);
          setTab(t);
        }}
      />
      {tab === "Batches" ? (
        <Batches
          below={() => {
            setBelow(true);
            setTab("MOQ campaigns");
          }}
          onSummary={(id) => {
            setSummaryBatch(id);
            setTab("Procurement summary");
          }}
        />
      ) : tab === "MOQ campaigns" ? (
        <Campaigns initialBelow={below} />
      ) : (
        <ProcurementSummary key={summaryBatch} initialBatch={summaryBatch} />
      )}
    </div>
  );
}

function ProcurementSummary({ initialBatch = "" }: { initialBatch?: string }) {
  const allowed = useAllowed("reports.procurement.read");
  const canReadBatches = useAllowed("batches.read");
  const batches = useResource<Batch[]>(["batches"], canReadBatches ? "/admin/batches" : null);
  const campaigns = useResource<Campaign[]>(
    ["campaigns"],
    useAllowed("moq_campaigns.read") ? "/admin/moq-campaigns" : null,
  );
  const [batchId, setBatchId] = useState(initialBatch);
  const [campaignId, setCampaignId] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const params = new URLSearchParams({ limit: "50", offset: String(offset) });
  if (batchId) params.set("batch_id", batchId);
  if (campaignId) params.set("campaign_id", campaignId);
  if (search.trim()) params.set("search", search.trim());
  const report = useResource<SupplierSummary>(
    ["procurement-summary", batchId, campaignId, search, offset],
    allowed ? `/admin/reports/procurement-summary?${params}` : null,
  );
  async function download(format: "csv" | "xlsx" | "pdf") {
    if (downloading) return;
    setDownloading(true);
    setError(null);
    try {
      const suffix = format === "csv" ? "" : `.${format}`;
      const exportParams = new URLSearchParams();
      if (batchId) exportParams.set("batch_id", batchId);
      if (campaignId) exportParams.set("campaign_id", campaignId);
      if (search.trim()) exportParams.set("search", search.trim());
      const filter = exportParams.size ? `?${exportParams}` : "";
      const blob = await api.download(`/admin/reports/procurement-summary/export${suffix}${filter}`);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `procurement-summary.${format}`;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not export the summary.");
    } finally {
      setDownloading(false);
    }
  }
  if (!allowed) return <Card role="alert">Supplier summary access is unavailable.</Card>;
  return (
    <div className="space-y-5">
      <Card className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold">Procurement summary</h2>
          <p className="mt-1 max-w-2xl text-sm text-muted">
            Quantities by product and variant. Open batches are provisional; closed batches show frozen
            procurement quantities.
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <FormField label="Batch">
            <select
              className="rounded-lg border border-line bg-white p-2.5"
              value={batchId}
              onChange={(event) => {
                setBatchId(event.target.value);
                setCampaignId("");
                setOffset(0);
              }}
            >
              <option value="">All batches</option>
              {batches.data?.map((batch) => (
                <option key={batch.id} value={batch.id}>
                  {batch.reference} · {batch.name}
                </option>
              ))}
            </select>
          </FormField>
          <FormField label="Campaign">
            <select
              className="rounded-lg border border-line bg-white p-2.5"
              value={campaignId}
              onChange={(event) => {
                setCampaignId(event.target.value);
                setOffset(0);
              }}
            >
              <option value="">All campaigns</option>
              {campaigns.data
                ?.filter((campaign) => !batchId || campaign.batch_id === batchId)
                .map((campaign) => (
                  <option key={campaign.id} value={campaign.id}>
                    {campaign.name}
                  </option>
                ))}
            </select>
          </FormField>
          <FormField label="Product, variant or SKU">
            <Input
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setOffset(0);
              }}
              placeholder="Search supplier lines"
            />
          </FormField>
          <Button variant="outline" disabled={downloading} onClick={() => void download("csv")}>
            Export CSV
          </Button>
          <Button variant="outline" disabled={downloading} onClick={() => void download("xlsx")}>
            Export XLSX
          </Button>
          <Button variant="outline" disabled={downloading} onClick={() => void download("pdf")}>
            Export PDF
          </Button>
        </div>
      </Card>
      <ErrorNotice error={error} />
      <QueryPanel query={report}>
        {(data) => (
          <>
            <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-7">
              {Object.entries(data.totals).map(([key, value]) => (
                <Card key={key}>
                  <p className="text-xs capitalize text-muted">{key.replaceAll("_", " ")}</p>
                  <p className="mt-1 text-xl font-bold">{value}</p>
                </Card>
              ))}
            </div>
            {data.items.length ? (
              <SupplierGroups items={data.items} />
            ) : (
              <Card className="text-sm text-muted">No supplier quantities match these filters.</Card>
            )}
            <div className="flex items-center justify-between text-sm">
              <span>
                {data.total} variant/offer rows · as of <DateText value={data.as_of} />
              </span>
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - 50))}
                >
                  Previous
                </Button>
                <Button
                  variant="outline"
                  disabled={offset + 50 >= data.total}
                  onClick={() => setOffset(offset + 50)}
                >
                  Next
                </Button>
              </div>
            </div>
          </>
        )}
      </QueryPanel>
    </div>
  );
}

function Buyers({ row }: { row: SupplierItem }) {
  const [open, set] = useState(false);
  const allowed = useAllowed("orders.read");
  if (!allowed) return null;
  return (
    <details onToggle={(e) => set(e.currentTarget.open)} className="mt-2 border-t py-2 text-sm">
      <summary className="cursor-pointer font-semibold text-brand">
        Customers · {row.variant_name} · {row.campaign_name ?? "Preorder"}
      </summary>
      {open && (
        <OrderBrowser
          scope={{
            batch_id: row.batch_id,
            variant_id: row.variant_id,
            ...(row.campaign_id ? { campaign_id: row.campaign_id } : { purchase_type: "preorder" }),
          }}
        />
      )}
    </details>
  );
}
function SupplierGroups({ items }: { items: SupplierItem[] }) {
  const groups = new Map<string, SupplierItem[]>();
  for (const item of items) {
    const key = `${item.batch_id}:${item.product_id ?? item.product_name}`;
    groups.set(key, [...(groups.get(key) ?? []), item]);
  }
  return (
    <div className="space-y-3">
      {[...groups].map(([key, rows]) => {
        const first = rows[0];
        return (
          <details key={key} className="rounded-xl border border-line bg-white" open>
            <summary className="cursor-pointer p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="font-bold">{first.product_name}</p>
                  <p className="mt-1 text-xs text-muted">
                    {first.batch_reference} · {first.batch_name} · {first.shipping_method} ·{" "}
                    {first.batch_status}
                  </p>
                </div>
                <div className="text-xs text-muted">
                  Visible rows: {rows.reduce((sum, row) => sum + row.ordered_units, 0)} ordered ·{" "}
                  {rows.reduce((sum, row) => sum + row.payment_qualified_units, 0)} payment-qualified ·{" "}
                  {rows.some((row) => row.final_units !== null)
                    ? `${rows.reduce((sum, row) => sum + (row.final_units ?? 0), 0)} final`
                    : "final pending"}
                </div>
              </div>
            </summary>
            <div className="border-t border-line p-3">
              <DataTable
                rows={rows}
                columns={[
                  { accessorKey: "variant_name", header: "Variant" },
                  { accessorKey: "sku", header: "SKU" },
                  {
                    id: "campaign",
                    header: "Offer / campaign",
                    cell: ({ row }) => (
                      <span>
                        {row.original.campaign_name ?? "Preorder"}
                        {row.original.qualification_mode && (
                          <span className="block text-xs text-muted">
                            {row.original.qualification_mode.replaceAll("_", " ")} · minimum{" "}
                            {row.original.campaign_minimum}
                          </span>
                        )}
                      </span>
                    ),
                  },
                  { accessorKey: "ordered_units", header: "Ordered" },
                  { accessorKey: "payment_qualified_units", header: "Payment qualified" },
                  { accessorKey: "pending_units", header: "Pending / unqualified" },
                  {
                    accessorKey: "final_units",
                    header: "Final to buy",
                    cell: ({ row }) => row.original.final_units ?? "Pending",
                  },
                  {
                    accessorKey: "received_units",
                    header: "Variant receipts",
                    cell: ({ row }) => row.original.received_units ?? "—",
                  },
                ]}
              />
              {rows.map((row) => (
                <Buyers key={row.offer_id} row={row} />
              ))}
              <p className="mt-2 text-xs text-muted">
                Receipts are counted once per variant across offers. Summary cards use all matching rows,
                including other pages.
              </p>
            </div>
          </details>
        );
      })}
    </div>
  );
}

function Batches({ onSummary, below }: { below: () => void; onSummary: (id: string) => void }) {
  const allowed = useAllowed("batches.read");
  const canCreate = useAllowed("batches.create");
  const canEdit = useAllowed("batches.update");
  const canOpen = useAllowed("batches.open");
  const canClose = useAllowed("batches.close");
  const canProcure = useAllowed("batches.procure");
  const canShip = useAllowed("batches.ship");
  const canArrive = useAllowed("batches.arrive");
  const list = useResource<Batch[]>(["batches"], allowed ? "/admin/batches" : null);
  const [selected, setSelected] = useState<string | null>(useSearchParams().get("batch"));
  const [editing, setEditing] = useState(false);
  const [detailTab, setDetailTab] = useState(
    useSearchParams().get("view") === "products" ? "Products and offers" : "Overview",
  );
  const [copy, duplicate] = useState<Batch | null>(null);
  const audit = useAllowed("audit_logs.read");
  const copyOffers = useAllowed("offers.create");
  const canReadOffers = useAllowed("offers.read"),
    canReadGroups = useAllowed("moq_campaigns.read");
  const mayCopy = canCreate && copyOffers && canReadOffers && canReadGroups;

  const detail = useResource<Batch>(["batch", selected], selected ? `/admin/batches/${selected}` : null);

  const items = useResource<BatchItems>(
    ["batch-items", selected],
    selected && detailTab === "Arrivals" ? `/admin/batches/${selected}/items` : null,
  );
  const action = useAdminMutation();
  const [shipDate, setShipDate] = useState("");
  const [receipts, setReceipts] = useState<Record<string, string>>({});
  function manage(b: Batch, tab = "Overview") {
    setEditing(false);
    duplicate(null);
    setSelected(b.id);
    setDetailTab(tab);
    setReceipts({});
    setShipDate("");
  }
  if (!allowed) return <Card role="alert">Procurement access is unavailable.</Card>;
  if (copy)
    return (
      <Duplicate
        key={copy.id}
        source={copy}
        saved={(b) => manage(b, "Products and offers")}
        cancel={() => duplicate(null)}
      />
    );
  if (editing)
    return (
      <BatchEditor
        batch={selected ? detail.data : undefined}
        cancel={() => setEditing(false)}
        saved={(b) => manage(b, selected ? "Overview" : "Products and offers")}
      />
    );
  return (
    <div className="space-y-5">
      {!selected ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-lg font-bold">Batch overview</h3>
            {canCreate && <Button onClick={() => setEditing(true)}>New batch</Button>}
          </div>
          <QueryPanel query={list} empty="No batches yet. Create a batch to prepare your first preorder.">
            {(rows) => (
              <BatchList
                rows={rows}
                below={below}
                manage={manage}
                duplicate={mayCopy ? duplicate : undefined}
              />
            )}
          </QueryPanel>
        </>
      ) : (
        <div className="flex flex-wrap justify-between gap-2">
          <Button variant="outline" onClick={() => setSelected(null)}>
            ← All batches
          </Button>
          {mayCopy && detail.data && (
            <Button variant="outline" onClick={() => duplicate(detail.data!)}>
              Duplicate batch
            </Button>
          )}
        </div>
      )}
      {selected && (
        <QueryPanel query={detail}>
          {(batch) => (
            <Card className="space-y-5">
              <div className="flex flex-wrap justify-between gap-3">
                <div>
                  <h3 className="text-xl font-bold">{batch.name}</h3>
                  <p className="text-sm text-muted">
                    {batch.reference} · {batch.shipping_method} freight
                  </p>
                </div>
                <Status value={batch.status} />
              </div>
              <Tabs
                items={[
                  "Overview",
                  ...(canReadOffers && canReadGroups ? ["Products and offers"] : []),
                  ...(canReadGroups ? ["MOQ campaigns"] : []),
                  "Customer orders",
                  "Procurement summary",
                  "Arrivals",
                  ...(audit ? ["Activity"] : []),
                ]}
                current={detailTab}
                onChange={setDetailTab}
              />
              <p className="text-sm">
                Closes <DateText value={batch.closes_at} /> · estimated arrival{" "}
                <DateText value={batch.estimated_arrival_at} />
              </p>
              <p className="text-sm text-muted">{batch.description}</p>
              <div className="flex flex-wrap gap-2">
                {detailTab === "Overview" && (
                  <Button variant="outline" onClick={() => onSummary(batch.id)}>
                    View procurement summary
                  </Button>
                )}
                {canEdit && !["cancelled", "arrived"].includes(batch.status) && (
                  <Button variant="outline" onClick={() => setEditing(true)}>
                    {["open", "draft"].includes(batch.status) ? "Edit batch" : "Update ETA"}
                  </Button>
                )}
                {canOpen &&
                  batch.status === "draft" &&
                  canReadOffers &&
                  canReadGroups &&
                  detailTab !== "Products and offers" && (
                    <Button onClick={() => setDetailTab("Products and offers")}>Review and open</Button>
                  )}
                {canOpen && batch.status === "draft" && detailTab === "Products and offers" && (
                  <Button
                    variant="outline"
                    onClick={() =>
                      void action.execute({
                        path: `/admin/batches/${batch.id}/open`,
                        method: "POST",
                        confirm:
                          "Open the batch only? Draft campaigns and inactive offers will stay inactive.",
                      })
                    }
                  >
                    Open without activating offers
                  </Button>
                )}
                {canClose && batch.status === "open" && new Date(batch.closes_at) <= new Date() && (
                  <Button
                    onClick={() =>
                      void action.execute({
                        path: `/admin/batches/${batch.id}/close`,
                        method: "POST",
                        confirm: "Close this expired batch and finalize qualifying orders?",
                      })
                    }
                  >
                    Close batch
                  </Button>
                )}
                {canProcure && batch.status === "closed" && (
                  <Button
                    onClick={() =>
                      void action.execute({
                        path: `/admin/batches/${batch.id}/procure`,
                        method: "POST",
                        confirm: "Confirm supplier procurement for this batch?",
                      })
                    }
                  >
                    Confirm procurement
                  </Button>
                )}
              </div>
              {canShip && batch.status === "procured" && (
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    await action.execute({
                      path: `/admin/batches/${batch.id}/ship`,
                      method: "POST",
                      body: shipDate ? { estimated_arrival_at: lagosDateTimeToIso(shipDate) } : {},
                      confirm: "Mark this batch in transit?",
                    });
                  }}
                  className="flex flex-wrap items-end gap-2"
                >
                  <FormField label="Estimated arrival (optional)">
                    <Input
                      type="datetime-local"
                      value={shipDate}
                      onChange={(e) => setShipDate(e.target.value)}
                    />
                  </FormField>
                  <Button type="submit" disabled={action.pending}>
                    Mark shipped
                  </Button>
                </form>
              )}
              {detailTab === "Products and offers" && canReadOffers && canReadGroups && (
                <OfferDesk key={batch.id} batch={batch} />
              )}
              {detailTab === "MOQ campaigns" && <Campaigns batch={batch} />}
              {detailTab === "Activity" && audit && <History id={batch.id} />}
              {detailTab === "Overview" && (
                <div className="grid gap-2 sm:grid-cols-3">
                  {["Prepare offers", "Accept orders", "Close & qualify", "Purchase", "Ship", "Receive"].map(
                    (label, i) => {
                      const stage = ["draft", "open", "closed", "procured", "in_transit", "arrived"].indexOf(
                        batch.status,
                      );
                      return (
                        <div
                          key={label}
                          className={
                            "rounded-lg p-3 text-sm " + (i === stage ? "bg-brand text-white" : "bg-canvas")
                          }
                        >
                          {i < stage ? "✓ " : i + 1 + ". "}
                          {label}
                        </div>
                      );
                    },
                  )}
                </div>
              )}
              {detailTab === "Procurement summary" && <ProcurementSummary initialBatch={batch.id} />}
              <div hidden={detailTab !== "Arrivals"} className="space-y-3">
                <h4 className="font-semibold">Aggregated supplier items and shortages</h4>
                <QueryPanel query={items} empty="No finalized procurement lines yet.">
                  {(data) =>
                    data.items.length ? (
                      <DataTable
                        rows={data.items}
                        columns={[
                          {
                            id: "variant",
                            header: "Product / variant",
                            cell: ({ row }) => (
                              <span>
                                <strong>{row.original.product_name}</strong>
                                <span className="block text-xs text-muted">
                                  {row.original.variant_name} · {row.original.sku}
                                </span>
                              </span>
                            ),
                          },
                          { accessorKey: "quantity", header: "Required" },
                          { accessorKey: "received_quantity", header: "Received" },
                          { accessorKey: "shortage_quantity", header: "Shortage" },
                          {
                            accessorKey: "requires_review",
                            header: "Review",
                            cell: ({ row }) => (
                              <Status value={row.original.requires_review ? "Required" : "Clear"} />
                            ),
                          },
                        ]}
                      />
                    ) : (
                      <p className="text-sm text-muted">No finalized procurement lines yet.</p>
                    )
                  }
                </QueryPanel>
              </div>
              {detailTab === "Arrivals" &&
                canArrive &&
                batch.status === "in_transit" &&
                items.data &&
                items.data.items.length > 0 && (
                  <form
                    onSubmit={async (e) => {
                      e.preventDefault();
                      await action.execute({
                        path: `/admin/batches/${batch.id}/arrive`,
                        method: "POST",
                        body: {
                          receipts: items.data.items.map((item) => ({
                            variant_id: item.variant_id,
                            cumulative_quantity: Number(receipts[item.variant_id] ?? item.received_quantity),
                          })),
                        },
                        confirm: "Record these cumulative arrival quantities?",
                      });
                    }}
                    className="space-y-3"
                  >
                    <h4 className="font-semibold">Record arrival</h4>
                    <p className="text-xs text-muted">
                      Enter cumulative received quantities for every variant. Shortages remain flagged for
                      review.
                    </p>
                    {items.data.items.map((item) => (
                      <FormField
                        key={item.variant_id}
                        label={`${item.product_name} · ${item.variant_name} (${item.sku}; required ${item.quantity})`}
                      >
                        <Input
                          type="number"
                          min={item.received_quantity}
                          value={receipts[item.variant_id] ?? String(item.received_quantity)}
                          onChange={(e) =>
                            setReceipts((current) => ({ ...current, [item.variant_id]: e.target.value }))
                          }
                        />
                      </FormField>
                    ))}
                    <Button type="submit" disabled={action.pending}>
                      Record arrival
                    </Button>
                  </form>
                )}
              {detailTab === "Customer orders" && (
                <OrderBrowser key={batch.id} scope={{ batch_id: batch.id }} />
              )}
              <ErrorNotice error={action.error} />
            </Card>
          )}
        </QueryPanel>
      )}
    </div>
  );
}

function BatchEditor({
  batch,
  cancel,
  saved,
}: {
  batch?: Batch;
  cancel: () => void;
  saved: (batch: Batch) => void;
}) {
  const etaOnly = !!batch && !["draft", "open"].includes(batch.status);

  const [name, setName] = useState(batch?.name ?? "");
  const [description, setDescription] = useState(batch?.description ?? "");
  const [shipping, setShipping] = useState(batch?.shipping_method ?? "air");
  const [closes, setCloses] = useState(isoToLagosDateTime(batch?.closes_at));
  const [arrival, setArrival] = useState(isoToLagosDateTime(batch?.estimated_arrival_at));
  const action = useAdminMutation();
  async function save(event: React.FormEvent) {
    event.preventDefault();
    const body = {
      name,
      description: description || null,
      ...(batch ? { version: batch.version } : {}),
      ...(batch && closes === isoToLagosDateTime(batch.closes_at)
        ? {}
        : { closes_at: lagosDateTimeToIso(closes) }),
      ...(batch && arrival === isoToLagosDateTime(batch.estimated_arrival_at)
        ? {}
        : { estimated_arrival_at: arrival ? lagosDateTimeToIso(arrival) : null }),
      ...(!batch || batch.status === "draft" ? { shipping_method: shipping } : {}),
    };
    const result = await action.execute<Batch>({
      path: batch ? `/admin/batches/${batch.id}` : "/admin/batches",
      method: batch ? "PATCH" : "POST",
      body,
      confirm:
        batch && batch.shipping_method !== shipping
          ? "Reset all prices, approvals and shipping fees on this draft? Review them again before opening."
          : batch && batch.status !== "draft"
            ? "Save schedule changes and queue updates for affected customers?"
            : undefined,
    });
    if (result) saved(result);
  }
  return (
    <Card>
      <h3 className="mb-3 font-semibold">{batch ? "Edit batch" : "New batch"}</h3>
      <form onSubmit={save} className="grid gap-3 sm:grid-cols-2">
        <FormField label="Name">
          <Input disabled={etaOnly} required value={name} onChange={(e) => setName(e.target.value)} />
        </FormField>
        {(!batch || batch.status === "draft") && (
          <FormField label="Shipping method">
            <select
              className="w-full rounded-lg border border-line p-2.5"
              value={shipping}
              onChange={(e) => {
                setShipping(e.target.value);
                setArrival("");
              }}
            >
              <option value="air">Air</option>
              <option value="sea">Sea</option>
            </select>
          </FormField>
        )}
        <FormField
          label="Closes at"
          hint={batch?.status === "open" ? "WAT · extension only" : "Africa/Lagos time"}
        >
          <Input
            disabled={etaOnly}
            required
            type="datetime-local"
            value={closes}
            onChange={(e) => setCloses(e.target.value)}
          />
        </FormField>
        <FormField label="Estimated arrival" hint="Africa/Lagos time; after closing">
          <Input type="datetime-local" value={arrival} onChange={(e) => setArrival(e.target.value)} />
        </FormField>
        <FormField label="Description">
          <textarea
            disabled={etaOnly}
            className="min-h-20 w-full rounded-lg border border-line p-2.5"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </FormField>
        <div className="sm:col-span-2 space-y-3">
          <ErrorNotice error={action.error} />
          <FormActions pending={action.pending} cancel={cancel} />
        </div>
      </form>
    </Card>
  );
}

function Campaigns({ batch, initialBelow = false }: { batch?: Batch; initialBelow?: boolean }) {
  const [below, setBelow] = useState(initialBelow);
  const allowed = useAllowed("moq_campaigns.read");
  const canManage = useAllowed("moq_campaigns.manage");
  const list = useResource<Campaign[]>(["campaigns"], allowed ? "/admin/moq-campaigns" : null);
  const campaignParam = useSearchParams().get("campaign");
  const [selected, setSelected] = useState<string | null>(batch ? null : campaignParam);
  const [editing, setEditing] = useState(false);
  const detail = useResource<Campaign>(
    ["campaign", selected],
    selected ? `/admin/moq-campaigns/${selected}` : null,
  );

  const batches = useResource<Batch[]>(["batches"], allowed ? "/admin/batches" : null);
  const action = useAdminMutation();
  if (!allowed) return <Card role="alert">MOQ campaign access is unavailable.</Card>;
  return (
    <div className="space-y-5">
      {!selected &&
        !editing &&
        canManage &&
        (!batch ||
          (["draft", "open"].includes(batch.status) && Date.parse(batch.closes_at) > Date.now())) && (
          <Button
            onClick={() => {
              setSelected(null);
              setEditing(true);
            }}
          >
            New campaign
          </Button>
        )}
      {editing && (
        <CampaignEditor
          key={selected ?? "new"}
          campaign={selected ? detail.data : undefined}
          batches={batch ? [batch] : (batches.data ?? [])}
          cancel={() => setEditing(false)}
          saved={(row) => {
            setSelected(row.id);
            setEditing(false);
          }}
        />
      )}
      {!selected && !editing && (
        <>
          <button
            aria-pressed={below}
            className="ml-2 rounded-lg border border-line p-2 text-sm aria-pressed:bg-blue-50"
            onClick={() => setBelow(!below)}
          >
            Below target {below ? "×" : ""}
          </button>
          <QueryPanel query={list}>
            {(rows) => (
              <DataTable
                rows={rows.filter(
                  (c) =>
                    (!batch || c.batch_id === batch.id) &&
                    (!below || (c.status === "open" && !c.threshold_met)),
                )}
                onSelect={(row) => {
                  setSelected(row.id);
                  setEditing(false);
                }}
                columns={[
                  { accessorKey: "name", header: "Campaign" },
                  {
                    id: "batch",
                    header: "Batch",
                    cell: ({ row }) => batches.data?.find((b) => b.id === row.original.batch_id)?.name ?? "—",
                  },
                  {
                    id: "actions",
                    header: "Actions",
                    cell: ({ row }) => (
                      <button
                        className="font-semibold text-brand"
                        onClick={() => setSelected(row.original.id)}
                      >
                        Manage
                      </button>
                    ),
                  },
                  {
                    accessorKey: "qualification_mode",
                    header: "Qualification",
                    cell: ({ row }) =>
                      row.original.qualification_mode === "pooled" ? "Combined orders" : "Single buyer",
                  },
                  {
                    id: "progress",
                    header: "Target progress",
                    cell: ({ row }) => (
                      <strong>
                        {row.original.qualification_mode === "pooled"
                          ? (row.original.qualified_quantity ?? "—")
                          : (row.original.largest_qualified_order_units ?? "—")}{" "}
                        / {row.original.min_quantity}
                        <span className="block text-xs font-normal text-muted">
                          {row.original.qualification_mode === "pooled" ? "Combined units" : "Largest order"}{" "}
                          · {row.original.threshold_met ? "Met" : "Not met"}
                        </span>
                      </strong>
                    ),
                  },
                  { accessorKey: "min_quantity", header: "Minimum" },
                  {
                    accessorKey: "status",
                    header: "Status",
                    cell: ({ row }) => <Status value={row.original.status} />,
                  },
                ]}
              />
            )}
          </QueryPanel>
        </>
      )}
      {selected && !editing && (
        <Button variant="outline" onClick={() => setSelected(null)}>
          ← Campaigns
        </Button>
      )}
      {selected && !editing && (
        <QueryPanel query={detail}>
          {(campaign) => (
            <Card className="space-y-4">
              <h3 className="text-xl font-bold">{campaign.name}</h3>
              <details>
                <summary className="cursor-pointer font-semibold text-brand">
                  Customer orders and exports
                </summary>
                <OrderBrowser key={campaign.id} scope={{ campaign_id: campaign.id }} />
              </details>
              <p className="text-sm">
                Status <Status value={campaign.status} /> · mode{" "}
                {campaign.qualification_mode.replaceAll("_", " ")} · target {campaign.min_quantity} ·
                qualified {campaign.qualified_quantity ?? "—"}
              </p>
              {campaign.qualification_mode === "single_buyer" && (
                <p className="text-sm">
                  Largest qualifying order · {campaign.largest_qualified_order_units ?? "—"} units
                </p>
              )}
              <p className="text-sm">Threshold met: {campaign.threshold_met ? "Yes" : "No"}</p>
              <p className="text-sm text-muted">{campaign.terms || campaign.description}</p>
              <div className="flex gap-2">
                {canManage &&
                  campaign.status === "open" &&
                  (campaign.terms_locked ? (
                    <p className="text-sm text-muted">An active offer or order has locked these terms.</p>
                  ) : (
                    <Button variant="outline" onClick={() => setEditing(true)}>
                      Edit campaign
                    </Button>
                  ))}
                {canManage && campaign.status === "draft" && (
                  <>
                    <Button variant="outline" onClick={() => setEditing(true)}>
                      Edit
                    </Button>
                    <Button
                      disabled={
                        !batches.data?.some(
                          (b) =>
                            b.id === campaign.batch_id &&
                            b.status === "open" &&
                            Date.parse(b.closes_at) > Date.now(),
                        )
                      }
                      onClick={() =>
                        void action.execute({
                          path: `/admin/moq-campaigns/${campaign.id}/open`,
                          method: "POST",
                          confirm: "Open this campaign? The parent batch must be open.",
                        })
                      }
                    >
                      {batches.data?.some(
                        (b) =>
                          b.id === campaign.batch_id &&
                          b.status === "open" &&
                          Date.parse(b.closes_at) > Date.now(),
                      )
                        ? "Open campaign"
                        : "Open parent batch first"}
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

function CampaignEditor({
  campaign,
  batches,
  cancel,
  saved,
}: {
  campaign?: Campaign;
  batches: Batch[];
  cancel: () => void;
  saved: (campaign: Campaign) => void;
}) {
  const [batchId, setBatchId] = useState(campaign?.batch_id ?? (batches.length === 1 ? batches[0].id : ""));
  const [name, setName] = useState(campaign?.name ?? "");
  const [min, setMin] = useState(String(campaign?.min_quantity ?? ""));
  const [mode, setMode] = useState(campaign?.qualification_mode ?? "pooled");
  const [description, setDescription] = useState(campaign?.description ?? "");
  const [terms, setTerms] = useState(campaign?.terms ?? "");
  const action = useAdminMutation();
  async function save(event: React.FormEvent) {
    event.preventDefault();
    const body = {
      name,
      min_quantity: Number(min),
      qualification_mode: mode,
      description: description || null,
      terms: terms || null,
      ...(campaign ? { version: campaign.version } : { batch_id: batchId }),
    };
    const result = await action.execute<Campaign>({
      path: campaign ? `/admin/moq-campaigns/${campaign.id}` : "/admin/moq-campaigns",
      method: campaign ? "PATCH" : "POST",
      body,
    });
    if (result) saved(result);
  }
  return (
    <Card>
      <h3 className="mb-3 font-semibold">{campaign ? "Edit campaign" : "New campaign"}</h3>
      <form onSubmit={save} className="grid gap-3 sm:grid-cols-2">
        {!campaign && (
          <FormField label="Batch">
            <select
              required
              className="w-full rounded-lg border border-line p-2.5"
              value={batchId}
              onChange={(e) => setBatchId(e.target.value)}
            >
              <option value="">Choose batch</option>
              {batches
                .filter(
                  (batch) =>
                    ["draft", "open"].includes(batch.status) && Date.parse(batch.closes_at) > Date.now(),
                )
                .map((batch) => (
                  <option key={batch.id} value={batch.id}>
                    {batch.reference} · {batch.name}
                  </option>
                ))}
            </select>
          </FormField>
        )}
        <FormField label="Name">
          <Input required value={name} onChange={(e) => setName(e.target.value)} />
        </FormField>
        <FormField label="Minimum quantity">
          <Input required type="number" min="1" value={min} onChange={(e) => setMin(e.target.value)} />
        </FormField>
        <FormField
          label="Qualification mode"
          hint="Pooled combines compatible qualifying orders; single buyer requires one customer to meet the minimum."
        >
          <select
            className="w-full rounded-lg border border-line p-2.5"
            value={mode}
            onChange={(e) => setMode(e.target.value)}
          >
            <option value="pooled">Pooled purchase</option>
            <option value="single_buyer">Single-buyer purchase</option>
          </select>
        </FormField>
        <FormField label="Description">
          <textarea
            className="min-h-20 w-full rounded-lg border border-line p-2.5"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </FormField>
        <FormField label="Customer terms">
          <textarea
            className="min-h-20 w-full rounded-lg border border-line p-2.5"
            value={terms}
            onChange={(e) => setTerms(e.target.value)}
          />
        </FormField>
        <div className="sm:col-span-2 space-y-3">
          <ErrorNotice error={action.error} />
          <FormActions pending={action.pending} cancel={cancel} />
        </div>
      </form>
    </Card>
  );
}
