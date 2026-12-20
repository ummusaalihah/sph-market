"use client";
import { useState } from "react";
import { priceApprovalRequest } from "./contracts";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card } from "@/components/ui/card";
import { lagosDateTimeToIso } from "./date-range";
import {
  DataTable,
  DateText,
  ErrorNotice,
  FormField,
  Money,
  QueryPanel,
  Status,
  useAdminMutation,
  useAllowed,
  useResource,
} from "./shared";
import type { Batch, Campaign } from "./procurement";

const selectStyle = "w-full rounded-lg border border-line bg-white p-2.5 text-sm";
type Offer = {
  id: string;
  product: string;
  product_id: string;
  variant: string;
  variant_id: string;
  sku: string;
  minimum: number;
  price: string;
  shipping: string;
  pending: string | null;
  proposal_key?: string;
  proposed_shipping?: string;
  proposed_mode?: string;
  dynamic: boolean;
  campaign_id: string | null;
  campaign: string | null;
  issue: string | null;
  overlap: string[];
  active: boolean;
  stamp: string;
};
type Group = {
  id: string;
  name: string;
  version: number;
  mode: string;
  minimum: number;
  terms: string | null;
  reviewed?: boolean;
  status: string;
};
type Plan = { version: number; offers: Offer[]; campaigns: Group[] };
type Variant = { id: string; product: string; name: string; sku: string };
const title = (o: Offer) => o.product + " · " + o.variant;
const canActivate = (o: Offer) => !o.active && (!o.issue || o.issue === "Publish product after activation");
const live = (b: Batch) => ["draft", "open"].includes(b.status) && Date.parse(b.closes_at) > Date.now();
function usePlan(id: string) {
  return useResource<Plan>(["batch-plan", id], "/admin/batches/" + id + "/plan");
}

export function VariantPicker({
  batch,
  products = [],
  done,
}: {
  batch: Batch;
  products?: string[];
  done: (added?: boolean) => void;
}) {
  const [search, find] = useState(""),
    [offset, page] = useState(0),
    [chosen, set] = useState<Record<string, Variant>>({}),
    [group, pick] = useState(""),
    [min, minimum] = useState("1");
  const params = new URLSearchParams({ q: search, offset: String(offset) });
  products.forEach((id) => params.append("products", id));
  const variants = useResource<{ more: boolean; variants: Variant[] }>(
    ["purchase-picker", params.toString()],
    "/admin/batch-variants?" + params,
  );
  const plan = usePlan(batch.id),
    action = useAdminMutation();
  const selected = Object.values(chosen);
  const existing = new Set(
    plan.data?.offers.filter((o) => (o.campaign_id ?? "") === group).map((o) => o.variant_id),
  );
  function toggle(v: Variant) {
    set((old) => {
      const next = { ...old };
      if (next[v.id]) delete next[v.id];
      else next[v.id] = v;
      return next;
    });
  }
  const eligible = variants.data?.variants.filter((v) => !existing.has(v.id)) ?? [];
  return (
    <div className="space-y-3 rounded-xl border border-line bg-canvas p-4">
      <div className="flex items-center justify-between">
        <strong>Add variants to {batch.name}</strong>
        <Button variant="ghost" onClick={() => done()}>
          Close
        </Button>
      </div>
      <div className="grid gap-3 md:grid-cols-[2fr_2fr_1fr]">
        <FormField label="Product or SKU">
          <Input
            type="search"
            value={search}
            onChange={(e) => {
              find(e.target.value);
              page(0);
            }}
            placeholder="Search variants"
          />
        </FormField>
        <FormField label="Purchase option">
          <select
            className={selectStyle}
            value={group}
            onChange={(e) => {
              pick(e.target.value);
              set({});
            }}
          >
            <option value="">Preorder</option>
            {plan.data?.campaigns
              .filter((c) => ["draft", "open"].includes(c.status))
              .map((c) => (
                <option key={c.id} value={c.id}>
                  Group buy · {c.name}
                </option>
              ))}
          </select>
        </FormField>
        <FormField label="Minimum units">
          <Input type="number" min={1} value={min} onChange={(e) => minimum(e.target.value)} />
        </FormField>
      </div>
      <p className="text-xs text-muted">
        New offers start inactive. Create shared group buys under MOQ campaigns.
      </p>
      {plan.isError && <p role="alert">Could not check existing offers.</p>}
      <QueryPanel query={variants}>
        {(data) => (
          <>
            <div className="flex flex-wrap gap-4 text-sm font-semibold text-brand">
              <button
                disabled={!eligible.length}
                onClick={() => set({ ...chosen, ...Object.fromEntries(eligible.map((v) => [v.id, v])) })}
              >
                Select page
              </button>
              <button onClick={() => set({})}>Clear selection</button>
            </div>
            <div className="max-h-72 overflow-y-auto rounded-lg border border-line bg-white divide-y divide-line">
              {data.variants.map((v) => (
                <label key={v.id} className="flex cursor-pointer items-center gap-3 p-3 text-sm">
                  <input
                    type="checkbox"
                    checked={!!chosen[v.id]}
                    disabled={existing.has(v.id)}
                    onChange={() => toggle(v)}
                  />
                  <span className="flex-1">
                    {v.product} · {v.name} <span className="text-muted">{v.sku}</span>
                  </span>
                  {existing.has(v.id) && "Already added"}
                </label>
              ))}
              {!data.variants.length && <p className="p-3">No matching active variants.</p>}
            </div>
            <div className="flex gap-2">
              <Button variant="outline" disabled={!offset} onClick={() => page(offset - 30)}>
                Previous
              </Button>
              <Button variant="outline" disabled={!data.more} onClick={() => page(offset + 30)}>
                Next
              </Button>
            </div>
          </>
        )}
      </QueryPanel>
      <ErrorNotice error={action.error} />
      <Button
        disabled={
          !plan.data ||
          plan.isError ||
          !selected.length ||
          !Number.isInteger(+min) ||
          +min < 1 ||
          action.pending ||
          !live(batch)
        }
        onClick={async () => {
          const ok = await action.execute({
            path: "/admin/offers",
            method: "POST",
            body: selected.map((v) => ({
              variant_id: v.id,
              batch_id: batch.id,
              moq_campaign_id: group || null,
              purchase_type: group ? "moq" : "preorder",
              min_order_quantity: +min,
            })),
          });
          if (ok) done(true);
        }}
      >
        Add {selected.length} variants
      </Button>
    </div>
  );
}

export function CatalogueBatch({ products, clear }: { products: string[]; clear: () => void }) {
  const [id, pick] = useState(""),
    [added, finish] = useState(false);
  const batches = useResource<Batch[]>(["batches"], "/admin/batches");
  const batch = batches.data?.find((b) => b.id === id);
  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <strong>{products.length} products selected</strong>
        <select
          className={selectStyle + " max-w-xs"}
          value={id}
          aria-label="Add to batch"
          onChange={(e) => {
            pick(e.target.value);
            finish(false);
          }}
        >
          <option value="">Add to batch…</option>
          {batches.data?.filter(live).map((b) => (
            <option key={b.id} value={b.id}>
              {b.name} · {b.shipping_method} · {b.status}
            </option>
          ))}
        </select>
        <Button variant="ghost" onClick={clear}>
          Clear selection
        </Button>
      </div>
      {batches.isError && <p role="alert">Could not load batches.</p>}
      {batch &&
        (added ? (
          <Link className="text-brand underline" href={"/procurement?batch=" + batch.id + "&view=products"}>
            Manage offers in {batch.name} →
          </Link>
        ) : (
          <VariantPicker
            key={id}
            batch={batch}
            products={products}
            done={(ok) => (ok ? finish(true) : pick(""))}
          />
        ))}
    </Card>
  );
}

function OfferName({ o }: { o: Offer }) {
  return (
    <div className="min-w-40">
      <strong>{title(o)}</strong>
      <p className="text-xs text-muted">
        {o.sku} · {o.campaign ?? "Preorder"} · Min {o.minimum}
      </p>
      {o.overlap.length > 0 && (
        <p className="text-xs text-amber-800">Also offered in {o.overlap.join(", ")}</p>
      )}
    </div>
  );
}

export function Duplicate({
  source,
  cancel,
  saved,
}: {
  source: Batch;
  cancel: () => void;
  saved: (b: Batch) => void;
}) {
  const plan = usePlan(source.id);
  return (
    <Card className="space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="text-xl font-bold">Duplicate {source.name}</h3>
        <Button variant="ghost" onClick={cancel}>
          Cancel
        </Button>
      </div>
      <QueryPanel query={plan}>{(data) => <CopyForm source={source} plan={data} saved={saved} />}</QueryPanel>
    </Card>
  );
}

function CopyForm({ source, plan, saved }: { source: Batch; plan: Plan; saved: (b: Batch) => void }) {
  const owner = useAllowed("pricing.update");
  const [snapshot] = useState(plan),
    [key] = useState(() => crypto.randomUUID()),
    [freight, ship] = useState(source.shipping_method),
    [mode, price] = useState(owner ? "retain" : "manual"),
    [selected, set] = useState(snapshot.offers.map((o) => o.id)),
    [groups, edit] = useState(snapshot.campaigns),
    [fees, setFees] = useState<Record<string, string>>({}),
    [prices, setPrices] = useState<Record<string, string>>({});
  const rows = snapshot.offers.filter((o) => selected.includes(o.id));
  const changed = freight !== source.shipping_method;
  const action = useAdminMutation();
  const included = groups.filter((c) => rows.some((o) => o.campaign_id === c.id));
  function patch(c: Group, values: Partial<Group>) {
    edit(groups.map((g) => (c.id === g.id ? { ...g, ...values } : g)));
  }
  function choose(ids: string[]) {
    set(ids);
    edit(groups.map((c) => ({ ...c, reviewed: false })));
  }
  return (
    <form
      className="space-y-4"
      onSubmit={async (e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        const result = await action.execute<Batch>({
          path: "/admin/batches/" + source.id + "/duplicate",
          method: "POST",
          body: {
            key,
            version: snapshot.version,
            name: String(form.get("name")).trim(),
            description: form.get("description") || null,
            shipping_method: freight,
            closes_at: lagosDateTimeToIso(String(form.get("close"))),
            estimated_arrival_at: form.get("eta") ? lagosDateTimeToIso(String(form.get("eta"))) : null,
            pricing: mode,
            offers: rows.map((o) => ({
              id: o.id,
              stamp: o.stamp,
              ...(mode !== "manual" && Number(o.price) > 0
                ? { shipping: fees[o.id] ?? o.shipping, price: prices[o.id] ?? o.price }
                : {}),
            })),
            campaigns: included.map(({ id, version, name, mode, terms, minimum, reviewed }) => ({
              id,
              version,
              name,
              mode,
              terms,
              minimum,
              reviewed,
            })),
          },
        });
        if (result) saved(result);
      }}
    >
      <p className="text-sm text-muted">
        A new draft with its own reference. Orders, stock, payments and approvals stay with the original.
      </p>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <FormField label="Batch name">
          <Input required name="name" maxLength={150} defaultValue={(source.name + " copy").slice(0, 150)} />
        </FormField>
        <FormField label="Freight">
          <select
            className={selectStyle}
            value={freight}
            onChange={(e) => {
              ship(e.target.value);
              setFees({});
            }}
          >
            <option value="air">Air</option>
            <option value="sea">Sea</option>
          </select>
        </FormField>
        <FormField label="New deadline · WAT">
          <Input required name="close" type="datetime-local" />
        </FormField>
        <FormField label="Expected arrival · WAT">
          <Input name="eta" type="datetime-local" />
        </FormField>
        <div className="sm:col-span-2">
          <FormField label="Description">
            <Input name="description" defaultValue={source.description ?? ""} />
          </FormField>
        </div>
        <div className="sm:col-span-2">
          <FormField label="Pricing">
            <select className={selectStyle} value={mode} onChange={(e) => price(e.target.value)}>
              {owner && (
                <>
                  <option value="retain">Review previous prices as fixed prices</option>
                  <option value="fx">Recalculate dynamic prices with current FX</option>
                </>
              )}
              <option value="manual">Leave unpriced for manual setup</option>
            </select>
          </FormField>
        </div>
      </div>
      {mode !== "manual" && (
        <p className="text-sm text-muted">
          All prices require fresh approval. {mode === "fx" && "Fixed prices stay fixed. "}{" "}
          {changed && "Freight changed. Enter new shipping fees before saving."}
        </p>
      )}
      {source.status === "open" &&
        Date.parse(source.closes_at) > Date.now() &&
        rows.some((o) => o.active) && (
          <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
            The source is still open. Review overlapping offers before opening this copy.
          </p>
        )}
      <div className="flex flex-wrap items-center gap-4 text-sm">
        <strong>
          {rows.length} of {snapshot.offers.length} offers
        </strong>
        <button type="button" className="text-brand" onClick={() => choose(snapshot.offers.map((o) => o.id))}>
          Select all
        </button>
        <button type="button" className="text-brand" onClick={() => choose([])}>
          Clear
        </button>
      </div>
      <div className="max-h-96 divide-y overflow-auto rounded-lg border border-line">
        {snapshot.offers.map((o) => (
          <div className="flex flex-wrap items-center gap-3 p-3 text-sm" key={o.id}>
            <label className="flex flex-1 items-center gap-3">
              <input
                type="checkbox"
                checked={selected.includes(o.id)}
                onChange={(e) =>
                  choose(e.target.checked ? [...selected, o.id] : selected.filter((id) => id !== o.id))
                }
              />
              <OfferName o={o} />
            </label>
            {selected.includes(o.id) &&
              mode !== "manual" &&
              (Number(o.price) > 0 ? (
                <>
                  {mode === "fx" && o.dynamic ? (
                    <span>Recalculate FX</span>
                  ) : (
                    <FormField label="Price ₦">
                      <Input
                        type="number"
                        className="w-32"
                        required
                        step=".01"
                        min=".01"
                        value={prices[o.id] ?? o.price}
                        onChange={(e) => setPrices({ ...prices, [o.id]: e.target.value })}
                      />
                    </FormField>
                  )}
                  <FormField label="Shipping ₦">
                    <Input
                      className="w-32"
                      type="number"
                      required
                      min="0"
                      step=".01"
                      value={fees[o.id] ?? (changed ? "" : o.shipping)}
                      onChange={(e) => setFees({ ...fees, [o.id]: e.target.value })}
                    />
                  </FormField>
                </>
              ) : (
                <span>Unpriced</span>
              ))}
          </div>
        ))}
      </div>
      {included.map((c) => (
        <fieldset key={c.id} className="space-y-3 rounded-lg border border-line p-3 text-sm">
          <legend className="font-semibold">Group buy · {c.name}</legend>
          <div className="grid gap-3 sm:grid-cols-3">
            <FormField label="Campaign">
              <Input required value={c.name} onChange={(e) => patch(c, { name: e.target.value })} />
            </FormField>
            <FormField label="Minimum units">
              <Input
                required
                type="number"
                min={1}
                value={c.minimum || ""}
                onChange={(e) => patch(c, { minimum: +e.target.value })}
              />
            </FormField>
            <FormField label="Qualification">
              <select
                className={selectStyle}
                value={c.mode}
                onChange={(e) => patch(c, { mode: e.target.value })}
              >
                <option value="pooled">Pooled</option>
                <option value="single_buyer">Single buyer</option>
              </select>
            </FormField>
          </div>
          <FormField label="Terms">
            <Input value={c.terms ?? ""} onChange={(e) => patch(c, { terms: e.target.value })} />
          </FormField>
          {snapshot.offers.some((o) => o.campaign_id === c.id && !selected.includes(o.id)) && (
            <label className="flex gap-2">
              <input
                required
                type="checkbox"
                checked={!!c.reviewed}
                onChange={(e) => patch(c, { reviewed: e.target.checked })}
              />
              I reviewed the target after removing variants.
            </label>
          )}
        </fieldset>
      ))}
      <ErrorNotice error={action.error} />
      <Button disabled={action.pending}>Save draft and review</Button>
    </form>
  );
}

export function OfferDesk({ batch }: { batch: Batch }) {
  const plan = usePlan(batch.id),
    [adding, add] = useState(false),
    canAdd = useAllowed("offers.create");
  return (
    <div className="space-y-4">
      {live(batch) &&
        canAdd &&
        (adding ? (
          <VariantPicker batch={batch} done={() => add(false)} />
        ) : (
          <Button variant="outline" onClick={() => add(true)}>
            Add products
          </Button>
        ))}
      <QueryPanel query={plan}>
        {(data) => (
          <Readiness
            key={data.version + data.offers.map((o) => o.stamp).join("")}
            batch={batch}
            plan={data}
          />
        )}
      </QueryPanel>
    </div>
  );
}

function Readiness({ batch, plan }: { batch: Batch; plan: Plan }) {
  const { offers } = plan;
  const [filter, show] = useState("All"),
    [query, find] = useState(""),
    [selected, set] = useState<string[]>([]),
    [message, say] = useState("");
  const canApprove = useAllowed("pricing.approve");
  const canPrice = useAllowed("pricing.update"),
    canOpen = useAllowed("batches.open"),
    canActivateOffers = useAllowed("offers.activate"),
    canManage = useAllowed("moq_campaigns.manage");
  const action = useAdminMutation();
  const filters: Record<string, (o: Offer) => boolean> = {
    All: () => true,
    Ready: (o) => live(batch) && !o.issue && !o.active,
    Active: (o) => live(batch) && o.active,
    "Missing price": (o) => o.issue === "Missing price",
    "Awaiting approval": (o) => !!o.pending,
    "Inactive variant": (o) => o.issue === "Inactive variant",
    "Other checks": (o) =>
      !!o.issue && !["Missing price", "Awaiting approval", "Inactive variant"].includes(o.issue),
  };
  const visible = offers.filter(
    (o) =>
      filters[filter](o) &&
      [title(o), o.sku, o.campaign ?? ""].join(" ").toLowerCase().includes(query.trim().toLowerCase()),
  );
  const eligible = (o: Offer) =>
    canActivate(o) &&
    (!o.campaign_id ||
      canManage ||
      plan.campaigns.some((c) => c.id === o.campaign_id && c.status === "open"));
  const chosen = offers.filter((o) => selected.includes(o.id));
  const canLaunch = canActivateOffers && (batch.status === "open" || canOpen);
  const perform = async (pricing: boolean, price?: string, shipping?: string) => {
    const result = await action.execute({
      path: "/admin/batches/" + batch.id + (pricing ? "/prices" : "/launch"),
      method: "POST",
      body: {
        version: plan.version,
        campaign_versions: Object.fromEntries(plan.campaigns.map((c) => [c.id, c.version])),
        offers: chosen.map((o) => ({ id: o.id, stamp: o.stamp, ...(pricing ? { price, shipping } : {}) })),
      },
      confirm: pricing
        ? "Propose fixed prices for " +
          chosen.length +
          " offers? This replaces pending proposals. Existing orders keep their agreed prices."
        : (batch.status === "draft"
            ? "Open this batch, open selected group buys and activate "
            : "Activate ") +
          chosen.length +
          " offers? Other offers stay unchanged. Unpublished products will still need publishing.",
    });
    if (result) {
      set([]);
      say(pricing ? "Proposals saved. Review them in FX and pricing." : "Selection activated.");
    }
  };
  if (!offers.length)
    return <p className="text-sm text-muted">No products attached. Add variants to prepare this batch.</p>;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <strong>
          {new Set(offers.map((o) => o.product_id)).size} products ·{" "}
          {new Set(offers.map((o) => o.variant_id)).size} variants
        </strong>
        {canPrice && (
          <Link className="text-sm font-semibold text-brand underline" href="/pricing">
            Review pricing approvals →
          </Link>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        {Object.entries(filters).map(([key, test]) => (
          <button
            key={key}
            onClick={() => show(key)}
            aria-pressed={filter === key}
            className="rounded-lg border border-line px-3 py-2 text-sm aria-pressed:bg-brand aria-pressed:text-white"
          >
            {key} · {offers.filter(test).length}
          </button>
        ))}
      </div>
      <Input
        className="max-w-sm"
        type="search"
        placeholder="Search product, SKU or campaign"
        value={query}
        onChange={(e) => find(e.target.value)}
      />
      {live(batch) && (
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <strong>{selected.length} selected</strong>
          {canLaunch && (
            <button className="text-brand" onClick={() => set(visible.filter(eligible).map((o) => o.id))}>
              Select eligible results
            </button>
          )}
          {canPrice && (
            <button className="text-brand" onClick={() => set(visible.map((o) => o.id))}>
              Select all results
            </button>
          )}
          <button className="text-brand" onClick={() => set([])}>
            Clear
          </button>
        </div>
      )}
      {live(batch) && chosen.length > 0 && (
        <div className="space-y-3 rounded-lg bg-canvas p-3">
          {chosen.some((o) => !visible.includes(o)) && (
            <p className="text-sm text-amber-900">Some selected offers are hidden by filters.</p>
          )}
          {canLaunch && (
            <Button disabled={action.pending || !chosen.every(eligible)} onClick={() => void perform(false)}>
              {batch.status === "draft" ? "Open batch and activate" : "Activate"} {chosen.length}{" "}
              {chosen.length === 1 ? "offer" : "offers"}
            </Button>
          )}
          {canPrice && (
            <details>
              <summary className="cursor-pointer text-sm font-semibold text-brand">
                Set fixed price and shipping for selection
              </summary>
              <form
                className="mt-2 flex flex-wrap items-end gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  const data = new FormData(e.currentTarget);
                  void perform(true, String(data.get("price")), String(data.get("fee")));
                }}
              >
                <FormField label="Unit price ₦">
                  <Input name="price" type="number" min=".01" step=".01" required />
                </FormField>
                <FormField label="Shipping per unit ₦">
                  <Input name="fee" type="number" min="0" step=".01" required />
                </FormField>
                <Button disabled={action.pending} variant="outline">
                  Submit for approval
                </Button>
              </form>
            </details>
          )}
        </div>
      )}
      <ErrorNotice error={action.error} />
      {message && <p role="status">{message}</p>}
      {visible.length ? (
        <DataTable
          rows={visible}
          columns={[
            {
              id: "product",
              header: "Product and offer",
              cell: ({ row: { original: o } }) => (
                <div className="flex items-start gap-3">
                  {live(batch) && (canLaunch || canPrice) && (
                    <input
                      type="checkbox"
                      aria-label={"Select " + title(o) + " " + (o.campaign ?? "preorder")}
                      checked={selected.includes(o.id)}
                      onChange={(e) =>
                        set(e.target.checked ? [...selected, o.id] : selected.filter((i) => i !== o.id))
                      }
                    />
                  )}
                  <OfferName o={o} />
                </div>
              ),
            },
            {
              id: "price",
              header: "Price / shipping",
              cell: ({ row: { original: o } }) => (
                <div>
                  {Number(o.price) ? <Money value={o.price} /> : "—"}
                  <div className="text-xs text-muted">
                    Shipping <Money value={o.shipping} />
                  </div>
                  {o.pending && (
                    <div>
                      Proposed <Money value={o.pending} />
                      {o.proposed_shipping && (
                        <p className="text-xs">
                          Shipping <Money value={o.proposed_shipping} /> · {o.proposed_mode}
                        </p>
                      )}
                      {canApprove && live(batch) && o.proposal_key && o.proposed_shipping && (
                        <button
                          className="font-semibold text-brand underline"
                          disabled={action.pending}
                          onClick={() =>
                            void action.execute({
                              ...priceApprovalRequest(o.id, o.proposal_key!),
                              confirm:
                                "Approve " +
                                title(o) +
                                " for ₦" +
                                o.pending +
                                " plus ₦" +
                                o.proposed_shipping +
                                " shipping per unit?",
                            })
                          }
                        >
                          Approve price
                        </button>
                      )}
                    </div>
                  )}
                </div>
              ),
            },
            {
              id: "state",
              header: "Readiness",
              cell: ({ row: { original: o } }) => (
                <>
                  {o.issue && <div className="mb-1 text-amber-800">{o.issue}</div>}
                  <Status
                    value={!live(batch) ? "closed" : o.active ? "active" : o.issue ? "inactive" : "ready"}
                  />
                </>
              ),
            },
            {
              id: "edit",
              header: "Action",
              cell: ({ row }) => (
                <Link
                  className="text-brand underline"
                  href={"/products/" + row.original.product_id + "/edit"}
                >
                  Manage
                </Link>
              ),
            },
          ]}
        />
      ) : (
        <p>No matching offers.</p>
      )}
    </div>
  );
}

export function History({ id }: { id: string }) {
  const log = useResource<{ action: string; actor: string; time: string; entity: string }[]>(
    ["batch-activity", id],
    "/admin/batches/" + id + "/activity",
  );
  return (
    <QueryPanel query={log} empty="No recorded activity.">
      {(rows) => (
        <>
          <p className="text-sm text-muted">Most recent 100 changes</p>
          <DataTable
            rows={rows}
            columns={[
              { id: "when", header: "When", cell: ({ row }) => <DateText value={row.original.time} /> },
              { accessorKey: "actor", header: "By" },
              {
                id: "action",
                header: "Action",
                cell: ({ row }) => row.original.action.replaceAll(/[_.]/g, " "),
              },
            ]}
          />
        </>
      )}
    </QueryPanel>
  );
}

export function batchFilters(now: number): Record<string, (b: Batch) => boolean> {
  return {
    All: () => true,
    Draft: (b) => b.status === "draft",
    Open: (b) => b.status === "open" && Date.parse(b.closes_at) > now,
    "Closing in 48h": (b) =>
      b.status === "open" && Date.parse(b.closes_at) > now && Date.parse(b.closes_at) <= now + 172800000,
    "Awaiting closure": (b) => b.status === "open" && Date.parse(b.closes_at) <= now,
    "To purchase": (b) => b.status === "closed",
    "To ship": (b) => b.status === "procured",
    "In transit": (b) => b.status === "in_transit",
    Overdue: (b) =>
      !!b.estimated_arrival_at &&
      Date.parse(b.estimated_arrival_at) < now &&
      !["arrived", "cancelled", "draft"].includes(b.status),
    "Needs pricing": (b) => ["draft", "open"].includes(b.status) && b.pricing > 0,
  };
}
export function BatchList({
  rows,
  manage,
  duplicate,
  below,
}: {
  rows: Batch[];
  manage: (b: Batch, tab?: string) => void;
  duplicate?: (b: Batch) => void;
  below: () => void;
}) {
  const [filter, set] = useState("All"),
    [q, find] = useState("");
  const campaigns = useResource<Campaign[]>(
    ["campaigns"],
    useAllowed("moq_campaigns.read") ? "/admin/moq-campaigns" : null,
  );
  const filters = batchFilters(Date.now());
  const result = rows.filter(
    (b) =>
      filters[filter](b) &&
      [b.reference, b.name, b.shipping_method, b.status]
        .join(" ")
        .toLowerCase()
        .includes(q.trim().toLowerCase()),
  );
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
        {Object.entries(filters).map(([k, test]) => (
          <button
            key={k}
            aria-pressed={filter === k}
            className="rounded-xl border border-line bg-white p-3 text-left hover:border-brand aria-pressed:border-brand aria-pressed:bg-blue-50"
            onClick={() => {
              set(k);
              find("");
            }}
          >
            <span className="block text-xs font-medium text-muted">{k}</span>
            <strong className="text-xl">{rows.filter(test).length}</strong>
          </button>
        ))}
        {campaigns.data && (
          <button
            onClick={below}
            className="rounded-xl border border-line bg-white p-3 text-left hover:border-brand"
          >
            <span className="block text-xs text-muted">MOQ below target →</span>
            <strong className="text-xl">
              {campaigns.data.filter((c) => c.status === "open" && !c.threshold_met).length}
            </strong>
          </button>
        )}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <strong>
          {filter} · {result.length} batches
        </strong>
        <Input
          type="search"
          className="max-w-sm"
          placeholder="Search name, reference or freight"
          value={q}
          onChange={(e) => find(e.target.value)}
        />
      </div>
      {result.length ? (
        <DataTable
          rows={result}
          onSelect={(b) => manage(b)}
          columns={[
            {
              id: "batch",
              header: "Batch",
              cell: ({ row: { original: b } }) => (
                <>
                  <strong>{b.name}</strong>
                  <p className="text-xs text-muted">
                    {b.reference} · {b.shipping_method}
                  </p>
                </>
              ),
            },
            {
              id: "dates",
              header: "Deadline / arrival",
              cell: ({ row: { original: b } }) => (
                <>
                  <DateText value={b.closes_at} />
                  <div className="text-xs text-muted">
                    ETA <DateText value={b.estimated_arrival_at} />
                  </div>
                </>
              ),
            },
            {
              id: "state",
              header: "Status",
              cell: ({ row: { original: b } }) => (
                <Status value={filters["Awaiting closure"](b) ? "Awaiting closure" : b.status} />
              ),
            },
            {
              id: "counts",
              header: "Products / orders",
              cell: ({ row: { original: b } }) => (
                <div className="flex flex-col items-start text-brand">
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      manage(b, "Products and offers");
                    }}
                  >
                    {b.products ?? 0} products{b.pricing > 0 && " · " + b.pricing + " need pricing"}
                  </button>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      manage(b, "Customer orders");
                    }}
                  >
                    {b.orders ?? 0} orders
                  </button>
                </div>
              ),
            },
            {
              id: "manage",
              header: "Actions",
              cell: ({ row: { original: b } }) => (
                <div
                  className="flex flex-wrap gap-3 font-semibold text-brand"
                  onClick={(e) => e.stopPropagation()}
                >
                  <button onClick={() => manage(b)}>Manage</button>
                  {duplicate && <button onClick={() => duplicate(b)}>Duplicate</button>}
                </div>
              ),
            },
          ]}
        />
      ) : (
        <Card>No matching batches.</Card>
      )}
    </div>
  );
}
