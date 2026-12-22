import { CurrencyField } from "./currency";
import Link from "next/link";
import Image from "next/image";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  DateText,
  ErrorNotice,
  FormField,
  Money,
  Status,
  useAdminMutation,
  useAllowed,
  useResource,
} from "./shared";
import { Field } from "./product-fields";
import { BatchInfo, useOptions } from "./product-offers";
import { labels, hasPrice, selectStyle, type Offer, type Product, type Readiness } from "./product-types";

interface Preview {
  fingerprint: string;
  inputs: Record<string, string>;
  breakdown: { unit_total: string; converted?: string; landed?: string };
}
type Target = Pick<
  Offer,
  | "last_proposal_rejected"
  | "id"
  | "selling_price"
  | "pending_price"
  | "pricing_mode"
  | "supplier_price"
  | "supplier_currency"
  | "estimated_expenses"
  | "markup_percentage"
  | "shipping_fee"
> & { purchase_type: string; label: string };
function CurrentPrice({ offer }: { offer: Target }) {
  return (
    <div className="text-sm">
      {hasPrice(offer.selling_price) ? (
        <span className="text-green-800">
          Approved <Money value={offer.selling_price} /> · shipping <Money value={offer.shipping_fee} />
        </span>
      ) : (
        "Price not set"
      )}
      {offer.last_proposal_rejected && !offer.pending_price && (
        <p className="text-red-700">Last proposal rejected. Review the price before resubmitting.</p>
      )}
      {offer.pending_price && (
        <p className="text-amber-800">
          Pending <Money value={offer.pending_price} /> ·{" "}
          <Link href="/pricing" className="underline">
            Review owner approval
          </Link>
        </p>
      )}
    </div>
  );
}
export function PricingStep({ product, dirty }: { product: Product; dirty: (value: boolean) => void }) {
  const { offers, kind, describe, status } = useOptions(product),
    allowed = useAllowed("pricing.update"),
    [filter, setFilter] = useState(""),
    [ids, setIds] = useState<string[]>([]);
  const [editing, setEditing] = useState(false);
  function mark(value: boolean) {
    setEditing(value);
    dirty(value);
  }
  const choices = offers
    .filter((o) => !filter || kind(o) === filter)
    .map((o) => ({
      ...o,
      label: product.variants.find((v) => v.id === o.variant_id)?.name + " · " + describe(o),
    }));
  const targets = choices.filter((o) => ids.includes(o.id));
  return (
    <Card className="space-y-4">
      <h2 className="text-xl font-bold">Pricing</h2>
      <p className="text-sm">
        Select one or more offers, preview the customer total, then save. Pending prices require owner
        approval before they take effect.
      </p>
      {status}
      {!offers.length && !status && <p>Add purchase options first.</p>}
      <FormField label="Purchase option">
        <select
          className={selectStyle}
          disabled={editing}
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value);
            setIds([]);
            dirty(false);
          }}
        >
          <option value="">All purchase options</option>
          {[...new Set(offers.map(kind))].map((k) => (
            <option key={k} value={k}>
              {labels[k]}
            </option>
          ))}
        </select>
      </FormField>
      {allowed && !!choices.length && (
        <label className="block text-sm">
          <input
            type="checkbox"
            disabled={editing}
            checked={targets.length === choices.length}
            onChange={(e) => setIds(e.target.checked ? choices.map((o) => o.id) : [])}
          />{" "}
          Select all shown
        </label>
      )}
      {choices.map((o) => (
        <label key={o.id} className="flex items-center gap-3 rounded-lg border border-line p-3">
          {allowed && (
            <input
              type="checkbox"
              disabled={editing}
              checked={ids.includes(o.id)}
              onChange={(e) => setIds(e.target.checked ? [...ids, o.id] : ids.filter((id) => id !== o.id))}
            />
          )}
          <div>
            <strong>{o.label}</strong>
            <CurrentPrice offer={o} />
          </div>
        </label>
      ))}
      {allowed && targets.length > 0 && (
        <PriceEditor key={targets.map((o) => o.id).join()} targets={targets} dirty={mark} />
      )}
      {editing && (
        <Button
          variant="outline"
          onClick={() => {
            mark(false);
            setIds([]);
          }}
        >
          Discard price edits
        </Button>
      )}
    </Card>
  );
}
export function PriceEditor({ targets, dirty }: { targets: Target[]; dirty?: (value: boolean) => void }) {
  const first = targets.length === 1 ? targets[0] : undefined;
  const [mode, setMode] = useState(first?.pricing_mode ?? "fixed"),
    [selling, setSelling] = useState(first && hasPrice(first.selling_price) ? first.selling_price : ""),
    [supplier, setSupplier] = useState(first?.supplier_price ?? ""),
    [currency, setCurrency] = useState(first?.supplier_currency ?? ""),
    [expenses, setExpenses] = useState(first?.estimated_expenses ?? "0.00"),
    [markup, setMarkup] = useState(first?.markup_percentage ?? ""),
    [shipping, setShipping] = useState(first?.shipping_fee ?? "0.00");
  const [previews, setPreviews] = useState<Record<string, Preview>>({}),
    [message, setMessage] = useState(""),
    [working, setWorking] = useState(""),
    busy = useRef(false),
    action = useAdminMutation();
  function body(o: Target) {
    return {
      pricing_mode: mode,
      shipping_fee: o.purchase_type === "in_stock" ? "0.00" : shipping,
      ...(mode === "fixed"
        ? { selling_price: selling }
        : {
            supplier_price: supplier,
            supplier_currency: currency.trim().toUpperCase(),
            estimated_expenses: expenses,
            ...(markup ? { markup_percentage: markup } : {}),
          }),
    };
  }
  const [completed, setCompleted] = useState<string[]>([]);
  const remaining = targets.filter((o) => !completed.includes(o.id));
  const ready = remaining.length > 0 && remaining.every((o) => previews[o.id]);
  async function submit(save: boolean) {
    if (busy.current || (save && !ready)) return;
    busy.current = true;
    setWorking(save ? "Saving…" : "Calculating…");
    setMessage("");
    const results: Record<string, Preview> = {};
    let count = 0;
    try {
      for (const o of remaining) {
        const path = "/admin/offers/" + o.id;
        if (save) {
          const result = await action.execute<Offer>({
            path: path + "/pricing",
            batch: count + 1 < remaining.length ? "more" : "last",
            method: "PATCH",
            body: { ...body(o), expected_fingerprint: previews[o.id].fingerprint },
          });
          if (!result) {
            setCompleted([...completed, ...remaining.slice(0, count).map((r) => r.id)]);
            setMessage(
              completed.length +
                count +
                " of " +
                targets.length +
                " saved. Check " +
                o.label +
                " and preview the remaining offers.",
            );
            setPreviews({});
            return;
          }
        } else {
          const result = await action.execute<Preview>({
            path: path + "/price-preview",
            method: "POST",
            body: body(o),
          });
          if (!result) {
            setPreviews({});
            setMessage("Check " + o.label + " and preview again.");
            return;
          }
          results[o.id] = result;
        }
        count++;
      }
      setPreviews(results);
      if (save) {
        setCompleted([]);
        dirty?.(false);
        setMessage(count + completed.length + " saved. Check approval status above.");
      }
    } finally {
      busy.current = false;
      setWorking("");
    }
  }
  return (
    <div className="space-y-3 border-t border-line pt-4">
      <h3 className="font-bold">Price in Nigerian naira (₦)</h3>
      <fieldset
        className="grid gap-3 sm:grid-cols-2"
        disabled={!!working}
        onChange={() => {
          setPreviews({});
          dirty?.(true);
          setMessage("");
          action.clearError();
        }}
      >
        <FormField label="Pricing method">
          <select className={selectStyle} value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="fixed">Fixed selling price</option>
            <option value="dynamic">Calculated selling price</option>
          </select>
        </FormField>
        {mode === "fixed" ? (
          <Field
            label="Selling price (₦)"
            errors={action.fields}
            name="selling_price"
            inputMode="decimal"
            value={selling}
            onChange={(e) => setSelling(e.target.value)}
          />
        ) : (
          <>
            <Field
              label="Supplier cost"
              errors={action.fields}
              name="supplier_price"
              inputMode="decimal"
              value={supplier}
              onChange={(e) => setSupplier(e.target.value)}
            />
            <CurrencyField value={currency} cost={supplier} change={setCurrency} />
            <Field
              label="Estimated expenses (₦)"
              errors={action.fields}
              name="estimated_expenses"
              inputMode="decimal"
              value={expenses}
              onChange={(e) => setExpenses(e.target.value)}
            />
            <Field
              label="Markup % (optional)"
              errors={action.fields}
              name="markup_percentage"
              inputMode="decimal"
              value={markup}
              onChange={(e) => setMarkup(e.target.value)}
            />
          </>
        )}
        {targets.some((o) => o.purchase_type !== "in_stock") && (
          <Field
            name="shipping_fee"
            label="Shipping fee per procurement item (₦)"
            errors={action.fields}
            inputMode="decimal"
            value={shipping}
            onChange={(e) => setShipping(e.target.value)}
          />
        )}
      </fieldset>
      <p className="text-sm text-muted">
        In-stock items have no separate shipping fee. Procurement shipping is added once per item, after
        markup.
      </p>
      {targets.map((o) => {
        const result = previews[o.id];
        if (!result) return null;
        const p = result.inputs;
        return (
          <div key={o.id} className="space-y-1 rounded-lg bg-blue-50 p-3 text-sm">
            <strong>
              {o.label} ·{" "}
              {p.price_update_mode === "approval" ? "Owner approval required" : "Automatic publication"}
            </strong>
            {p.exchange_rate && (
              <>
                <p>
                  Supplier <Money currency={p.supplier_currency} value={p.supplier_price} /> × ₦
                  {p.exchange_rate} = <Money value={result.breakdown.converted} />
                </p>
                <p>
                  Source · {p.exchange_rate_source} ({p.exchange_rate_mode}) ·{" "}
                  {p.exchange_rate_effective_at && (
                    <>
                      <DateText value={p.exchange_rate_effective_at} /> Lagos
                    </>
                  )}
                </p>
                <p>
                  {p.exchange_rate_mode === "automatic"
                    ? "Freshness checked for this preview."
                    : "Manual rate remains active until replaced. Check its date."}
                </p>
                <p>
                  FX buffer {p.buffer_percentage}% + expenses <Money value={p.estimated_expenses} /> · landed
                  cost <Money value={result.breakdown.landed} /> · markup {p.markup_percentage}%
                </p>
              </>
            )}
            <p>
              Previous <Money value={o.selling_price} /> · Proposed selling price{" "}
              <Money value={p.selling_price} /> + shipping <Money value={p.shipping_fee} />
            </p>
            <strong>
              Customer total per unit <Money value={result.breakdown.unit_total} />
            </strong>
          </div>
        );
      })}
      {ready && (
        <p className="text-sm text-amber-800">
          Review all {remaining.length} offers above. Saving replaces existing proposals. Automatic prices
          take effect immediately.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" disabled={!!working} onClick={() => void submit(false)}>
          Preview calculation
        </Button>
        <Button disabled={!!working || !ready} onClick={() => void submit(true)}>
          Save pricing
        </Button>
      </div>
      <p role="status" className="text-sm">
        {working || message || (!ready ? "Preview the current inputs to enable saving." : "")}
      </p>
      <ErrorNotice error={action.error} />
    </div>
  );
}

export function ReviewStep({
  product,
  category,
  readiness,
  canPublish,
  go,
  dirty,
}: {
  product: Product;
  category?: string;
  readiness?: Readiness;
  canPublish: boolean;
  go: (step: number) => void;
  dirty: boolean;
}) {
  const { offers, batches, campaigns, describe, status } = useOptions(product),
    action = useAdminMutation();
  const terms = useResource<{ preorder_deposit_percentage: string }>(
    ["checkout-settings"],
    "/settings/checkout",
  );
  return (
    <Card className="space-y-4">
      <h2 className="text-xl font-bold">Review and publish</h2>
      <p className="text-sm text-muted">Customer preview · saved information</p>
      <div className="flex flex-wrap gap-2">
        {product.images.map((i) => (
          <Image
            key={i.id}
            unoptimized
            src={i.image_url}
            alt={i.alt_text || product.name}
            width={120}
            height={120}
            className="h-28 w-28 rounded-lg object-cover"
          />
        ))}
      </div>
      <h3 className="text-xl font-semibold">{product.name}</h3>
      <p>
        {category ?? (product.category_id ? "Assigned category" : "No category")} · /shop/{product.slug}
      </p>
      <p className="whitespace-pre-wrap">{product.description || "No description"}</p>
      <div className="flex flex-wrap gap-2">
        {["Product details", "Variants and images", "Purchase options", "Pricing"].map((label, i) => (
          <Button variant="outline" key={label} onClick={() => go(i)}>
            Edit {label}
          </Button>
        ))}
      </div>
      {status}
      {product.variants.map((v) => (
        <section key={v.id} className="space-y-3 rounded-lg border border-line p-3 text-sm">
          <h4 className="font-bold">
            {v.name} · {v.sku} <Status value={v.is_active} />
          </h4>
          {v.stock_quantity !== undefined && <p>{v.stock_quantity} available in stock</p>}
          {offers
            .filter((o) => o.variant_id === v.id)
            .map((o) => {
              const batch = batches.find((b) => b.id === o.batch_id),
                campaign = campaigns.find((c) => c.id === o.moq_campaign_id);
              return (
                <div key={o.id} className="space-y-2 border-t border-line pt-2">
                  <strong>{describe(o)}</strong> <Status value={o.is_active} />
                  <p>
                    Minimum {o.min_order_quantity} per order ·{" "}
                    {o.purchase_type === "in_stock"
                      ? "Full payment"
                      : terms.data
                        ? terms.data.preorder_deposit_percentage + "% initial payment"
                        : "Deposit confirmed at checkout"}
                  </p>
                  <CurrentPrice offer={{ ...o, label: describe(o) }} />
                  {batch && <BatchInfo batch={batch} />}
                  {campaign && (
                    <p>
                      {campaign.min_quantity} units{" "}
                      {campaign.qualification_mode === "pooled"
                        ? "combined across eligible orders"
                        : "in one eligible order"}{" "}
                      · <Status value={campaign.status} />
                    </p>
                  )}
                </div>
              );
            })}
        </section>
      ))}
      {dirty && <p className="text-amber-800">Save or clear unsaved edits before publishing.</p>}
      {product.is_active ? (
        <Link href={"/shop/" + product.slug} className="text-brand underline">
          View customer listing
        </Link>
      ) : (
        canPublish && (
          <Button
            disabled={dirty || action.pending || !readiness?.ready}
            onClick={() =>
              void action.execute({
                path: "/admin/products/" + product.id + "/status",
                method: "PATCH",
                body: { is_active: true },
                confirm: "Publish this product with its eligible offers?",
              })
            }
          >
            {action.pending ? "Publishing…" : "Publish product"}
          </Button>
        )
      )}
      <ErrorNotice error={action.error} />
    </Card>
  );
}
