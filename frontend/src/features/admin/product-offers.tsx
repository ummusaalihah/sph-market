import { OfferActions } from "./offer-actions";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";
import { lagosDateTimeToIso, isoToLagosDateTime } from "./date-range";
import {
  DateText,
  ErrorNotice,
  FormField,
  Money,
  Status,
  useAdminMutation,
  useAllowed,
  useResource,
  type Page,
} from "./shared";
import {
  labels,
  selectStyle,
  hasPrice,
  type Batch,
  type Campaign,
  type Product,
  type Offer,
  type Variant,
} from "./product-types";
const explanations: Record<string, string> = {
  pooled: "Combine eligible orders from multiple customers to reach the minimum quantity.",
  single_buyer:
    "One eligible order must independently reach the campaign minimum. Separate orders from one buyer do not combine. Once the campaign succeeds, smaller eligible orders are included.",
};

export function useOptions(product: Product) {
  const read = useAllowed("offers.read");
  const batches = useResource<Batch[]>(["batches"], useAllowed("batches.read") ? "/admin/batches" : null);
  const campaigns = useResource<Campaign[]>(
    ["campaigns"],
    useAllowed("moq_campaigns.read") ? "/admin/moq-campaigns" : null,
  );
  const query = useQuery({
    queryKey: ["admin", "product-offers", product.id],
    enabled: read && product.variants.length > 0,
    queryFn: async () => {
      const rows: Offer[] = [];
      while (true) {
        const page = await api.request<Page<Offer>>(
          "/admin/offers?product_id=" + product.id + "&limit=100&offset=" + rows.length,
        );
        rows.push(...page.items);
        if (!page.items.length || rows.length >= page.total) return rows;
      }
    },
  });
  // Older API instances may ignore the product filter during a rolling deployment.
  const variantIds = new Set(product.variants.map((variant) => variant.id));
  const offers = (query.data ?? []).filter((offer) => variantIds.has(offer.variant_id));
  function kind(o: Offer) {
    return campaigns.data?.find((c) => c.id === o.moq_campaign_id)?.qualification_mode ?? o.purchase_type;
  }
  function describe(o: Offer) {
    return [
      labels[kind(o)],
      batches.data?.find((b) => b.id === o.batch_id)?.reference,
      campaigns.data?.find((c) => c.id === o.moq_campaign_id)?.name,
    ]
      .filter(Boolean)
      .join(" · ");
  }
  const failed = [query, batches, campaigns].filter((q) => q.isError);
  const status = !read ? (
    <p>Offer access unavailable.</p>
  ) : failed.length ? (
    <Button variant="outline" onClick={() => failed.forEach((q) => void q.refetch())}>
      Retry loading purchase options
    </Button>
  ) : query.isLoading ? (
    <p role="status">Loading offers…</p>
  ) : null;
  return { batches: batches.data ?? [], campaigns: campaigns.data ?? [], offers, kind, describe, status };
}
export function BatchInfo({ batch }: { batch: Batch }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(timer);
  }, []);
  const minutes = Math.ceil((Date.parse(batch.closes_at) - now) / 60000);
  return (
    <div className="space-y-1 rounded-lg bg-canvas p-3 text-sm">
      <strong>
        {batch.name} · {batch.reference}
      </strong>{" "}
      <Status value={batch.status} />
      <p>{batch.shipping_method} freight · Lagos time</p>
      {batch.opens_at && (
        <p>
          Opened <DateText value={batch.opens_at} />
        </p>
      )}
      <p>
        Closes <DateText value={batch.closes_at} /> ·{" "}
        <span className={minutes <= 0 ? "text-red-700" : minutes < 1440 ? "text-amber-700" : ""}>
          {minutes <= 0 ? "Expired" : Math.floor(minutes / 60) + " h " + (minutes % 60) + " min remaining"}
        </span>
      </p>
      <p>
        Estimated arrival <DateText value={batch.estimated_arrival_at} />
      </p>
      {batch.status === "draft" && (
        <p className="text-amber-800">Open this draft batch before accepting purchases.</p>
      )}
    </div>
  );
}
function EditBatch({ batch }: { batch: Batch }) {
  const action = useAdminMutation(),
    canEdit = useAllowed("batches.update"),
    [error, setError] = useState<string | null>(null);
  if (!canEdit || batch.status !== "draft") return null;
  return (
    <details>
      <summary className="cursor-pointer text-sm text-brand">Edit batch draft</summary>
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          const closes_at = lagosDateTimeToIso(String(data.get("close"))),
            estimated_arrival_at = data.get("arrival")
              ? lagosDateTimeToIso(String(data.get("arrival")))
              : null;
          if (estimated_arrival_at && estimated_arrival_at <= closes_at) {
            setError("Estimated arrival must be after closing.");
            return;
          }
          setError(null);
          void action.execute({
            path: "/admin/batches/" + batch.id,
            method: "PATCH",
            body: { name: data.get("name"), closes_at, estimated_arrival_at },
            confirm: "Change this shared batch for all linked offers?",
          });
        }}
      >
        <FormField label="Batch name">
          <Input required name="name" defaultValue={batch.name} />
        </FormField>
        <FormField label="Closing time (Lagos)">
          <Input
            required
            name="close"
            type="datetime-local"
            defaultValue={isoToLagosDateTime(batch.closes_at)}
          />
        </FormField>
        <FormField label="Estimated arrival (Lagos)">
          <Input
            name="arrival"
            type="datetime-local"
            defaultValue={isoToLagosDateTime(batch.estimated_arrival_at)}
          />
        </FormField>
        <Button disabled={action.pending}>Update batch</Button>
        <ErrorNotice error={error ?? action.error} />
      </form>
    </details>
  );
}
export function OffersStep({ product, dirty }: { product: Product; dirty: (value: boolean) => void }) {
  const { batches, campaigns, offers, describe, status } = useOptions(product),
    action = useAdminMutation(),
    canCreate = useAllowed("offers.create");
  const [selected, setSelected] = useState<string[]>([]),
    [types, setTypes] = useState<string[]>([]),
    [batchId, setBatch] = useState(""),
    [campaignIds, setCampaigns] = useState<Record<string, string>>({}),
    [search, setSearch] = useState(""),
    [minimum, setMinimum] = useState<Record<string, string>>({}),
    [saved, setSaved] = useState("");
  const variants = product.variants.filter((v) => v.is_active),
    affected = variants.filter((v) => selected.includes(v.id)),
    batch = batches.find((b) => b.id === batchId);
  const procurement = types.some((k) => k !== "in_stock");
  function choose(id: string) {
    setBatch(id);
    setCampaigns({});
    setSearch("");
  }
  const plan = affected.flatMap((v) =>
    types.map((k) => ({
      variant_id: v.id,
      purchase_type: k === "pooled" || k === "single_buyer" ? "moq" : k,
      batch_id: k === "in_stock" ? null : batchId,
      moq_campaign_id: campaignIds[k] || null,
      min_order_quantity: Number(minimum[k] ?? 1),
    })),
  );
  const duplicate = plan.some((p) =>
    offers.some(
      (o) =>
        o.variant_id === p.variant_id &&
        o.purchase_type === p.purchase_type &&
        o.batch_id === p.batch_id &&
        o.moq_campaign_id === p.moq_campaign_id,
    ),
  );
  return (
    <div className="space-y-4">
      <Card className="space-y-4">
        <h2 className="text-xl font-bold">How can customers purchase this product?</h2>
        <Link
          href="/procurement"
          target="_blank"
          rel="noopener noreferrer"
          className="text-sm font-semibold text-brand underline"
        >
          Open procurement workspace ↗
        </Link>
        {status}
        {canCreate && (
          <>
            <form
              id="options"
              className="space-y-4"
              onChange={() => {
                dirty(true);
                setSaved("");
              }}
              onSubmit={async (event) => {
                event.preventDefault();
                if (!plan.length || duplicate) return;
                const result = await action.execute<Offer[]>({
                  path: "/admin/offers",
                  method: "POST",
                  body: plan,
                });
                if (result) {
                  setSelected([]);
                  setTypes([]);
                  dirty(false);
                  setSaved(result.length + " purchase options saved.");
                }
              }}
            >
              <fieldset disabled={action.pending} className="space-y-3">
                <div className="grid gap-2 sm:grid-cols-2">
                  {["in_stock", "preorder", "pooled", "single_buyer"].map((k) => (
                    <label key={k} className="rounded-lg border border-line p-3 text-sm font-semibold">
                      <input
                        type="checkbox"
                        checked={types.includes(k)}
                        onChange={(e) =>
                          setTypes(e.target.checked ? [...types, k] : types.filter((t) => t !== k))
                        }
                      />{" "}
                      {labels[k]} {explanations[k] && "(MOQ)"}
                      <span className="block text-xs font-normal text-muted">{explanations[k]}</span>
                    </label>
                  ))}
                </div>
                <fieldset className="space-y-2 text-sm">
                  <legend className="font-semibold">Apply to variants</legend>
                  {!variants.length && <p>Add an active variant first.</p>}
                  <label className="block">
                    <input
                      type="checkbox"
                      checked={!!variants.length && affected.length === variants.length}
                      onChange={(e) => setSelected(e.target.checked ? variants.map((v) => v.id) : [])}
                    />{" "}
                    All variants
                  </label>
                  {variants.map((v) => (
                    <label className="block" key={v.id}>
                      <input
                        type="checkbox"
                        checked={selected.includes(v.id)}
                        onChange={(e) =>
                          setSelected(
                            e.target.checked ? [...selected, v.id] : selected.filter((id) => id !== v.id),
                          )
                        }
                      />{" "}
                      {v.name} · {v.sku}{" "}
                      {types.includes("in_stock") &&
                        v.stock_quantity !== undefined &&
                        " · " + v.stock_quantity + " available"}
                    </label>
                  ))}
                </fieldset>
                {procurement && (
                  <>
                    <Input
                      type="search"
                      aria-label="Search batches"
                      placeholder="Search batch name or reference"
                      value={search}
                      onChange={(e) => setSearch(e.target.value)}
                    />
                    <FormField label="Procurement batch">
                      <select
                        className={selectStyle}
                        required
                        value={batchId}
                        onChange={(e) => choose(e.target.value)}
                      >
                        <option value="">Choose batch</option>
                        {batches
                          .filter(
                            (b) =>
                              ["draft", "open"].includes(b.status) &&
                              Date.parse(b.closes_at) > Date.now() &&
                              (b.id === batchId ||
                                (b.name + " " + b.reference).toLowerCase().includes(search.toLowerCase())),
                          )
                          .map((b) => (
                            <option key={b.id} value={b.id}>
                              {b.reference} · {b.name} · {b.status}
                            </option>
                          ))}
                      </select>
                    </FormField>
                    {batch && <BatchInfo batch={batch} />}
                  </>
                )}
                {types.map((k) => (
                  <div key={k} className="space-y-2 rounded-lg border border-line p-3">
                    <FormField label={labels[k] + " · minimum units per order"}>
                      <Input
                        type="number"
                        min="1"
                        required
                        value={minimum[k] ?? "1"}
                        onChange={(e) => setMinimum({ ...minimum, [k]: e.target.value })}
                      />
                    </FormField>
                    {explanations[k] && (
                      <>
                        <FormField
                          label={
                            k === "pooled"
                              ? "Group campaign and combined minimum"
                              : "Individual campaign and qualifying order threshold"
                          }
                        >
                          <select
                            required
                            className={selectStyle}
                            value={campaignIds[k] ?? ""}
                            onChange={(e) => setCampaigns({ ...campaignIds, [k]: e.target.value })}
                          >
                            <option value="">Choose campaign</option>
                            {campaigns
                              .filter(
                                (c) =>
                                  c.batch_id === batchId &&
                                  c.qualification_mode === k &&
                                  ["open", "draft"].includes(c.status),
                              )
                              .map((c) => (
                                <option key={c.id} value={c.id}>
                                  {c.name} · {c.min_quantity} units · {c.status}
                                </option>
                              ))}
                          </select>
                        </FormField>
                        <p className="text-xs text-muted">
                          Only orders meeting the required verified payment by closing count across variants
                          in this campaign. Open the campaign and batch before selling. Unsuccessful campaigns
                          allow a refund or consented rollover.
                        </p>
                      </>
                    )}
                  </div>
                ))}
              </fieldset>
            </form>
            {procurement && (
              <>
                {batch && <EditBatch key={batch.id} batch={batch} />}
                <ContextProcurement
                  batchId={batchId}
                  onBatch={choose}
                  onCampaign={(id, mode) => {
                    setCampaigns({ ...campaignIds, [mode]: id });
                    if (!types.includes(mode)) setTypes([...types, mode]);
                  }}
                />
              </>
            )}
            {!!plan.length && (
              <p className="rounded-lg bg-blue-50 p-3 text-sm">
                Review {plan.length} offers · {types.map((k) => labels[k]).join(", ")} ·{" "}
                {affected.map((v) => v.name + " (" + v.sku + ")").join(", ")}
              </p>
            )}
            {duplicate && (
              <p role="alert" className="text-amber-800">
                This option already exists. Edit it below, delete it to create a replacement, or narrow your
                selection.
              </p>
            )}
            <Button
              variant="outline"
              onClick={() => {
                setSelected([]);
                setTypes([]);
                setMinimum({});
                setBatch("");
                setCampaigns({});
                dirty(false);
                action.clearError();
              }}
            >
              Clear selection
            </Button>{" "}
            <Button form="options" disabled={!!status || !plan.length || duplicate || action.pending}>
              {action.pending ? "Saving…" : "Create purchase options"}
            </Button>
            <p role="status">{saved}</p>
            <ErrorNotice error={action.error} />
          </>
        )}
      </Card>
      {product.variants.map((v) => (
        <VariantOffers
          key={v.id}
          variant={v}
          onDeleted={() => {
            action.clearError();
            setSaved("Offer deleted. You can now create a replacement.");
          }}
          offers={offers.filter((o) => o.variant_id === v.id)}
          describe={describe}
        />
      ))}
    </div>
  );
}
function ContextProcurement({
  batchId,
  onBatch,
  onCampaign,
}: {
  batchId: string;
  onBatch: (id: string) => void;
  onCampaign: (id: string, mode: string) => void;
}) {
  const canCreateBatch = useAllowed("batches.create");
  const canCreateCampaign = useAllowed("moq_campaigns.manage");
  const batchAction = useAdminMutation();
  const campaignAction = useAdminMutation();
  const [name, setName] = useState("");
  const [shipping, setShipping] = useState("air");
  const [closes, setCloses] = useState("");
  const [arrival, setArrival] = useState("");
  const [campaignName, setCampaignName] = useState("");
  const [minimum, setMinimum] = useState("1");
  const [mode, setMode] = useState("pooled");
  const [validation, setValidation] = useState<string | null>(null);
  if (!canCreateBatch && !canCreateCampaign) return null;
  async function createBatch(event: FormEvent) {
    event.preventDefault();
    if (arrival && lagosDateTimeToIso(arrival) <= lagosDateTimeToIso(closes)) {
      setValidation("Estimated arrival must be after closing.");
      return;
    }
    setValidation(null);
    const created = await batchAction.execute<Batch>({
      path: "/admin/batches",
      method: "POST",
      body: {
        name: name.trim(),
        shipping_method: shipping,
        closes_at: lagosDateTimeToIso(closes),
        estimated_arrival_at: arrival ? lagosDateTimeToIso(arrival) : null,
        description: null,
      },
    });
    if (created) {
      onBatch(created.id);
      setName("");
      setCloses("");
      setArrival("");
    }
  }
  async function createCampaign(event: FormEvent) {
    event.preventDefault();
    if (!batchId) {
      setValidation("Choose or create a batch first.");
      return;
    }
    setValidation(null);
    const created = await campaignAction.execute<Campaign>({
      path: "/admin/moq-campaigns",
      method: "POST",
      body: {
        batch_id: batchId,
        name: campaignName.trim(),
        min_quantity: Number(minimum),
        qualification_mode: mode,
        description: null,
        terms: null,
      },
    });
    if (created) {
      onCampaign(created.id, mode);
      setCampaignName("");
    }
  }
  return (
    <div className="mt-4 grid gap-3 sm:grid-cols-2">
      {canCreateBatch && (
        <details className="rounded-lg border border-line p-3">
          <summary className="cursor-pointer text-sm font-semibold">Create a batch here</summary>
          <form onSubmit={createBatch} className="mt-3 space-y-3">
            <FormField label="Batch name">
              <Input required value={name} onChange={(event) => setName(event.target.value)} />
            </FormField>
            <FormField label="Shipping channel">
              <select
                className="w-full rounded-lg border border-line bg-white p-2.5"
                value={shipping}
                onChange={(event) => setShipping(event.target.value)}
              >
                <option value="air">Air</option>
                <option value="sea">Sea</option>
              </select>
            </FormField>
            <FormField label="Closing date and time (Africa/Lagos)">
              <Input
                required
                type="datetime-local"
                value={closes}
                onChange={(event) => setCloses(event.target.value)}
              />
            </FormField>
            <FormField label="Estimated arrival (Africa/Lagos)">
              <Input
                type="datetime-local"
                value={arrival}
                onChange={(event) => setArrival(event.target.value)}
              />
            </FormField>
            <Button disabled={batchAction.pending}>Save batch draft</Button>
            <ErrorNotice error={validation ?? batchAction.error} />
          </form>
        </details>
      )}
      {canCreateCampaign && (
        <details className="rounded-lg border border-line p-3">
          <summary className="cursor-pointer text-sm font-semibold">Create an MOQ campaign here</summary>
          <form onSubmit={createCampaign} className="mt-3 space-y-3">
            <p className="text-xs text-muted">
              Uses the selected batch. Open the batch and campaign in procurement when ready for orders.
            </p>
            <FormField label="Campaign name">
              <Input
                required
                value={campaignName}
                onChange={(event) => setCampaignName(event.target.value)}
              />
            </FormField>
            <FormField label="Campaign minimum units">
              <Input
                required
                type="number"
                min="1"
                value={minimum}
                onChange={(event) => setMinimum(event.target.value)}
              />
            </FormField>
            <fieldset className="space-y-2 text-sm">
              <legend>How should the minimum quantity be met?</legend>
              {["pooled", "single_buyer"].map((value) => (
                <label className="block" key={value}>
                  <input
                    type="radio"
                    name="qualification"
                    checked={mode === value}
                    onChange={() => setMode(value)}
                  />{" "}
                  {labels[value]}
                  <span className="block text-xs text-muted">{explanations[value]}</span>
                </label>
              ))}
            </fieldset>
            <Button disabled={!batchId || campaignAction.pending}>Save campaign draft</Button>
            <ErrorNotice error={validation ?? campaignAction.error} />
          </form>
        </details>
      )}
    </div>
  );
}

function VariantOffers({
  variant,
  onDeleted,
  offers,
  describe,
}: {
  variant: Variant;
  onDeleted: () => void;
  offers: Offer[];
  describe: (o: Offer) => string;
}) {
  const action = useAdminMutation(),
    adjustable = useAllowed("inventory.adjust"),
    update = useAllowed("offers.update");
  const [quantity, setQuantity] = useState(""),
    [reason, setReason] = useState("Opening stock"),
    retry = useRef<{ fingerprint: string; key: string } | null>(null);
  async function adjust(event: FormEvent) {
    event.preventDefault();
    const change = Number(quantity);
    if (!Number.isInteger(change) || change <= 0) return;
    const fingerprint = `${variant.id}:${change}:${reason}`;
    if (retry.current?.fingerprint !== fingerprint) retry.current = { fingerprint, key: crypto.randomUUID() };
    const result = await action.execute({
      path: `/admin/inventory/${variant.id}/adjustments`,
      method: "POST",
      body: { quantity_change: change, reason },
      headers: { "Idempotency-Key": retry.current.key },
      confirm: `Add ${change} units to ${variant.name}?`,
    });
    if (result) {
      setQuantity("");
      retry.current = null;
    }
  }

  return (
    <Card className="space-y-3">
      <h3 className="font-bold">
        {variant.name} · {variant.sku}
      </h3>
      {variant.stock_quantity !== undefined && <p>{variant.stock_quantity} units available</p>}
      {!offers.length && <p>No purchase options yet.</p>}
      {offers.map((o) => (
        <div key={o.id} className="space-y-2 rounded-lg border border-line p-3 text-sm">
          <strong>{describe(o)}</strong> <Status value={o.is_active} />
          <p>
            {hasPrice(o.selling_price) ? <Money value={o.selling_price} /> : "Price not set"} · minimum{" "}
            {o.min_order_quantity} per order
          </p>
          {!o.is_active && update && (
            <form
              className="flex items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                void action.execute({
                  path: "/admin/offers/" + o.id,
                  method: "PATCH",
                  body: { min_order_quantity: Number(new FormData(e.currentTarget).get("minimum")) },
                });
              }}
            >
              <FormField label="Override minimum">
                <Input name="minimum" required type="number" min="1" defaultValue={o.min_order_quantity} />
              </FormField>
              <Button variant="outline" disabled={action.pending}>
                Save minimum
              </Button>
            </form>
          )}
          <OfferActions
            offer={o}
            label={describe(o) + " · " + variant.name + " (" + variant.sku + ")"}
            disabled={action.pending}
            onDeleted={onDeleted}
          />
        </div>
      ))}
      {adjustable && offers.some((o) => o.purchase_type === "in_stock") && (
        <form
          onSubmit={adjust}
          className="grid gap-2 border-t border-line pt-3 sm:grid-cols-[120px_1fr_auto] sm:items-end"
        >
          <FormField label="Add stock units">
            <Input
              type="number"
              min="1"
              value={quantity}
              onChange={(event) => setQuantity(event.target.value)}
            />
          </FormField>
          <FormField label="Audit reason">
            <Input value={reason} onChange={(event) => setReason(event.target.value)} required />
          </FormField>
          <Button type="submit" disabled={!quantity || action.pending}>
            Record stock
          </Button>
        </form>
      )}
      <ErrorNotice error={action.error} />
    </Card>
  );
}
