"use client";

import { OfferActions } from "./offer-actions";
import { CurrencyRates } from "./currency-rates";
import { PriceEditor } from "./product-pricing";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { DataTable, DateText, ErrorNotice, FormField, Money, Pager, QueryPanel, SectionHeading, Status, Tabs, useAdminMutation, useAllowed, useResource, type Page } from "./shared";
import { priceApprovalRequest } from "./contracts";

interface Rate { id: string; base_currency: string; quote_currency: string; rate: string; source: string; source_type: string; is_active: boolean; effective_at: string }
interface Offer { activation_issue?: string | null; id: string; variant_id: string; purchase_type: string; batch_id: string | null; moq_campaign_id: string | null; selling_price: string; shipping_fee: string; min_order_quantity: number; is_active: boolean; pricing_mode?: string; supplier_price?: string | null; supplier_currency?: string | null; estimated_expenses?: string; markup_percentage?: string | null; pending_price?: string | null; pending_pricing_snapshot?: { fingerprint: string; inputs: Record<string, string> } | null }
interface VariantChoice { variant_id: string; product_name: string; variant_name: string; sku: string; is_active: boolean }
interface BatchChoice { id: string; reference: string; name: string; status: string }
interface CampaignChoice { id: string; batch_id: string; name: string; status: string }

export function PricingPage() { const ratesAllowed = useAllowed("exchange_rates.read"); const offersAllowed = useAllowed("offers.read"); const approvalsAllowed = useAllowed("pricing.approve"); const [tab, setTab] = useState(ratesAllowed ? "Exchange rates" : "Offers"); const tabs = [ratesAllowed ? "Exchange rates" : null, offersAllowed ? "Offers" : null, approvalsAllowed ? "Pending prices" : null].filter((value): value is string => value !== null); return <div className="space-y-6"><SectionHeading title="FX, pricing and offers" description="Prices are calculated and approved by the backend." /><Tabs items={tabs} current={tab} onChange={setTab} />{tab === "Exchange rates" ? <Rates /> : tab === "Offers" ? <Offers /> : <Pending />}</div>; }

function Rates() {
  const allowed = useAllowed("exchange_rates.read"); const [offset, setOffset] = useState(0); const [currencyFilter, setCurrencyFilter] = useState(""); const params = new URLSearchParams({ limit: "20", offset: String(offset) }); if (currencyFilter) params.set("base_currency", currencyFilter.toUpperCase());
  const rates = useResource<Page<Rate>>(["rates", offset, currencyFilter], allowed ? `/admin/exchange-rates?${params}` : null);
  if (!allowed) return <Card role="alert">FX access is unavailable.</Card>;
  return <div className="min-w-0 space-y-5"><CurrencyRates />
    <Card className="space-y-3"><div className="flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold">Exchange-rate history</h3><Input className="max-w-28" aria-label="Filter currency" placeholder="Currency" maxLength={3} value={currencyFilter} onChange={e => { setCurrencyFilter(e.target.value); setOffset(0); }} /></div><QueryPanel query={rates} empty="No exchange rates.">{page => <><DataTable rows={page.items} columns={[{ accessorKey: "base_currency", header: "Pair", cell: ({ row }) => `${row.original.base_currency}/${row.original.quote_currency}` }, { accessorKey: "rate", header: "Rate" }, { accessorKey: "source", header: "Source" }, { accessorKey: "source_type", header: "Type" }, { accessorKey: "is_active", header: "Active", cell: ({ row }) => <Status value={row.original.is_active} /> }, { accessorKey: "effective_at", header: "Effective", cell: ({ row }) => <DateText value={row.original.effective_at} /> }]} /><Pager page={page} onChange={setOffset} /></>}</QueryPanel></Card></div>;
}

function Offers() {
  const allowed = useAllowed("offers.read");
  const canCreate = useAllowed("offers.create");
  const canUpdate = useAllowed("offers.update");
  const canPrice = useAllowed("pricing.update");
  const canReadInventory = useAllowed("inventory.read");
  const canReadBatches = useAllowed("batches.read");
  const canReadCampaigns = useAllowed("moq_campaigns.read");
  const [offset, setOffset] = useState(0);
  const [type, setType] = useState("");
  const [variantFilter, setVariantFilter] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const params = new URLSearchParams({ limit: "20", offset: String(offset) });
  if (type) params.set("purchase_type", type);
  if (variantFilter) params.set("variant_id", variantFilter);
  const list = useResource<Page<Offer>>(
    ["offers", offset, type, variantFilter],
    allowed ? `/admin/offers?${params}` : null,
  );
  const detail = useResource<Offer>(["offer", selected], selected ? `/admin/offers/${selected}` : null);
  const action = useAdminMutation();
  const variants = useResource<VariantChoice[]>(
    ["inventory"],
    allowed && canReadInventory ? "/admin/inventory" : null,
  );
  const batches = useResource<BatchChoice[]>(
    ["batches"],
    canCreate && canReadBatches ? "/admin/batches" : null,
  );
  const campaigns = useResource<CampaignChoice[]>(
    ["campaigns"],
    canCreate && canReadCampaigns ? "/admin/moq-campaigns" : null,
  );
  const editor = useRef<HTMLDivElement>(null);
  const creator = useRef<HTMLDivElement>(null);
  const create = useAdminMutation();
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (selected && detail.data?.id === selected) editor.current?.scrollIntoView?.({ block: "start" });
  }, [selected, detail.data?.id]);
  function selectOffer(id: string) {
    setNotice("");
    setSelected(id);
    if (selected === id) editor.current?.scrollIntoView?.({ block: "start" });
  }
  function deleted(offer: Offer) {
    setSelected(null);
    setVariantId(offer.variant_id);
    setOfferType(offer.purchase_type);
    setBatchId(offer.batch_id ?? "");
    setCampaignId(offer.moq_campaign_id ?? "");
    setMinimum(String(offer.min_order_quantity));
    setOffset(0);
    action.clearError();
    create.clearError();
    setNotice(
      canCreate
        ? "Offer deleted. Review the previous selection below to create a replacement."
        : "Offer deleted.",
    );
    creator.current?.scrollIntoView?.({ block: "start" });
  }
  const variantLabel = (id: string) => {
    const item = variants.data?.find((row) => row.variant_id === id);
    return item ? `${item.product_name} · ${item.variant_name} · ${item.sku}` : "Variant details unavailable";
  };
  const [variantId, setVariantId] = useState("");
  const [batchId, setBatchId] = useState("");
  const [campaignId, setCampaignId] = useState("");
  const [offerType, setOfferType] = useState("in_stock");
  const [minimum, setMinimum] = useState("1");
  if (!allowed) return <Card role="alert">Offers access is unavailable.</Card>;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-3">
        <select
          aria-label="Variant filter"
          className="max-w-sm rounded-lg border border-line p-2.5"
          value={variantFilter}
          onChange={(e) => {
            setVariantFilter(e.target.value);
            setOffset(0);
          }}
        >
          <option value="">All variants</option>
          {variants.data?.map((row) => (
            <option key={row.variant_id} value={row.variant_id}>
              {row.product_name} · {row.variant_name} · {row.sku}
            </option>
          ))}
        </select>
        <select
          aria-label="Purchase type filter"
          className="rounded-lg border border-line p-2.5"
          value={type}
          onChange={(e) => {
            setType(e.target.value);
            setOffset(0);
          }}
        >
          <option value="">All types</option>
          <option value="in_stock">In stock</option>
          <option value="preorder">Preorder</option>
          <option value="moq">MOQ</option>
        </select>
      </div>
      <div ref={creator} className="scroll-mt-24">
        {notice && (
          <p role="status" className="mb-3 text-sm font-semibold">
            {notice}
          </p>
        )}
        {canCreate && (
          <Card>
            <h3 className="mb-3 font-semibold">New purchase offer</h3>
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                const result = await create.execute<Offer>({
                  path: "/admin/offers",
                  method: "POST",
                  body: {
                    variant_id: variantId,
                    purchase_type: offerType,
                    batch_id: offerType === "in_stock" ? null : batchId,
                    moq_campaign_id: offerType === "moq" ? campaignId : null,
                    min_order_quantity: Number(minimum),
                  },
                });
                if (result) {
                  selectOffer(result.id);
                  setVariantId("");
                }
              }}
              className="grid gap-3 sm:grid-cols-3"
            >
              <FormField label="Product and variant">
                <select
                  required
                  className="w-full rounded-lg border border-line p-2.5"
                  value={variantId}
                  onChange={(e) => setVariantId(e.target.value)}
                >
                  <option value="">Choose variant</option>
                  {variants.data
                    ?.filter((row) => row.is_active)
                    .map((row) => (
                      <option key={row.variant_id} value={row.variant_id}>
                        {row.product_name} · {row.variant_name} · {row.sku}
                      </option>
                    ))}
                </select>
              </FormField>
              <FormField label="Purchase type">
                <select
                  className="w-full rounded-lg border border-line p-2.5"
                  value={offerType}
                  onChange={(e) => {
                    setOfferType(e.target.value);
                    setBatchId("");
                    setCampaignId("");
                  }}
                >
                  <option value="in_stock">In stock</option>
                  <option value="preorder">Preorder</option>
                  <option value="moq">MOQ</option>
                </select>
              </FormField>
              <FormField label="Minimum quantity">
                <Input
                  required
                  type="number"
                  min="1"
                  value={minimum}
                  onChange={(e) => setMinimum(e.target.value)}
                />
              </FormField>
              {offerType !== "in_stock" && (
                <FormField label="Procurement batch">
                  <select
                    required
                    className="w-full rounded-lg border border-line p-2.5"
                    value={batchId}
                    onChange={(e) => {
                      setBatchId(e.target.value);
                      setCampaignId("");
                    }}
                  >
                    <option value="">Choose batch</option>
                    {batches.data
                      ?.filter((row) => ["draft", "open"].includes(row.status))
                      .map((row) => (
                        <option key={row.id} value={row.id}>
                          {row.reference} · {row.name}
                        </option>
                      ))}
                  </select>
                </FormField>
              )}
              {offerType === "moq" && (
                <FormField label="MOQ campaign">
                  <select
                    required
                    className="w-full rounded-lg border border-line p-2.5"
                    value={campaignId}
                    onChange={(e) => setCampaignId(e.target.value)}
                  >
                    <option value="">Choose campaign</option>
                    {campaigns.data
                      ?.filter((row) => row.batch_id === batchId && ["draft", "open"].includes(row.status))
                      .map((row) => (
                        <option key={row.id} value={row.id}>
                          {row.name}
                        </option>
                      ))}
                  </select>
                </FormField>
              )}
              <Button
                type="submit"
                disabled={
                  create.pending ||
                  !variants.data ||
                  (offerType !== "in_stock" && !batches.data) ||
                  (offerType === "moq" && !campaigns.data)
                }
              >
                Create offer
              </Button>
            </form>
            <ErrorNotice error={create.error} />
          </Card>
        )}
      </div>
      <QueryPanel query={list} empty="No offers match the filters.">
        {(page) => (
          <>
            <DataTable
              rows={page.items}
              onSelect={(row) => selectOffer(row.id)}
              columns={[
                {
                  id: "variant",
                  header: "Product and variant",
                  cell: ({ row }) => variantLabel(row.original.variant_id),
                },
                { accessorKey: "purchase_type", header: "Type" },
                {
                  accessorKey: "selling_price",
                  header: "Price",
                  cell: ({ row }) => <Money value={row.original.selling_price} />,
                },
                {
                  accessorKey: "is_active",
                  header: "Status",
                  cell: ({ row }) => <Status value={row.original.is_active} />,
                },
                {
                  id: "manage",
                  header: "Actions",
                  cell: ({ row }) => (
                    <Button
                      variant="outline"
                      onClick={(e) => {
                        e.stopPropagation();
                        selectOffer(row.original.id);
                      }}
                    >
                      Manage
                    </Button>
                  ),
                },
              ]}
            />
            <Pager page={page} onChange={setOffset} />
          </>
        )}
      </QueryPanel>
      <div ref={editor} className="scroll-mt-24">
        {selected && (
          <QueryPanel query={detail}>
            {(offer) => (
              <Card className="space-y-4">
                <h3 className="text-xl font-bold">{variantLabel(offer.variant_id)}</h3>
                <p className="text-sm">
                  {offer.purchase_type.replaceAll("_", " ")} ·{" "}
                  {offer.batch_id
                    ? (batches.data?.find((row) => row.id === offer.batch_id)?.reference ??
                      "Batch details unavailable")
                    : "Available stock"}{" "}
                  · minimum {offer.min_order_quantity}
                </p>
                <p className="text-sm">
                  Selling price <Money value={offer.selling_price} /> · shipping{" "}
                  <Money value={offer.shipping_fee} /> · <Status value={offer.is_active} />
                </p>
                <div className="flex flex-wrap gap-2">
                  {canUpdate && !offer.is_active && (
                    <form
                      onSubmit={async (e) => {
                        e.preventDefault();
                        await action.execute({
                          path: `/admin/offers/${offer.id}`,
                          method: "PATCH",
                          body: { min_order_quantity: Number(minimum) },
                        });
                      }}
                      className="flex gap-2"
                    >
                      <Input
                        aria-label="Minimum order quantity"
                        type="number"
                        min="1"
                        value={minimum}
                        onChange={(e) => setMinimum(e.target.value)}
                      />
                      <Button type="submit">Update minimum</Button>
                    </form>
                  )}
                </div>
                <OfferActions
                  key={offer.id}
                  offer={offer}
                  label={variantLabel(offer.variant_id) + " · " + offer.purchase_type}
                  disabled={action.pending}
                  onDeleted={() => deleted(offer)}
                />
                {canPrice && (
                  <PriceEditor
                    key={`${offer.id}:${offer.selling_price}:${offer.pending_price}`}
                    targets={[{ ...offer, label: "Selected offer" }]}
                  />
                )}
                {offer.pending_price && (
                  <p className="rounded-lg bg-amber-50 p-3 text-sm">
                    A price of <Money value={offer.pending_price} /> awaits approval. Recalculation may be
                    required if inputs changed.
                  </p>
                )}
                <ErrorNotice error={action.error} />
              </Card>
            )}
          </QueryPanel>
        )}
      </div>
    </div>
  );
}

function Pending() {
  const allowed = useAllowed("pricing.approve"); const list = useResource<Offer[]>(["pending-prices"], allowed ? "/admin/pricing/pending" : null); const action = useAdminMutation(); const [reason, setReason] = useState("");
  if (!allowed) return <Card role="alert">Price approval is owner-only.</Card>;
  return <div className="space-y-4"><QueryPanel query={list} empty="No pending pricing proposals.">{offers => <div className="space-y-3">{offers.map(offer => <Card key={offer.id} className="space-y-3"><h3 className="font-semibold">Offer {offer.id}</h3><p className="text-sm">Current <Money value={offer.selling_price} /> → proposed <Money value={offer.pending_price} /></p><p className="text-xs text-muted">Backend rechecks the proposal fingerprint against current inputs before approval.</p><div className="flex flex-wrap gap-2"><Button disabled={action.pending || !offer.pending_pricing_snapshot?.fingerprint} onClick={() => { const fingerprint = offer.pending_pricing_snapshot?.fingerprint; if (fingerprint) void action.execute({ ...priceApprovalRequest(offer.id, fingerprint), confirm: "Approve this pending price?" }); }}>Approve</Button><Input className="max-w-sm" aria-label={`Rejection reason for ${offer.id}`} placeholder="Rejection reason" value={reason} onChange={e => setReason(e.target.value)} /><Button variant="outline" disabled={action.pending || !reason.trim()} onClick={() => void action.execute({ path: `/admin/offers/${offer.id}/pricing/reject`, method: "POST", body: { reason }, confirm: "Reject this pricing proposal?" })}>Reject</Button></div></Card>)}</div>}</QueryPanel><ErrorNotice error={action.error} /></div>;
}
