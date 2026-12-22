import Image from "next/image";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorNotice, Status, useAdminMutation, useAllowed } from "./shared";
import { Field } from "./product-fields";
import { combinations, suggestSku, type Proposal } from "./variant-options";
import type { Product, Variant } from "./product-types";
import { ProductImages } from "./product-images";

export function VariantsStep({ product, dirty }: { product: Product; dirty: (value: boolean) => void }) {
  const action = useAdminMutation(),
    manage = useAllowed("variants.manage"),
    images = useAllowed("product_images.manage");
  const [editing, setEditing] = useState<Variant>(),
    [name, setName] = useState(""),
    [sku, setSku] = useState<string>(),
    [color, setColor] = useState(""),
    [size, setSize] = useState("");
  const [rows, setRows] = useState<Proposal[]>([]),
    [notice, setNotice] = useState("");
  const [bulk, setBulk] = useState(false);
  const path = "/admin/products/" + product.id + "/variants";
  const suggested = [color, size].filter(Boolean).join(" / ");
  const auto = (value: string) =>
    suggestSku(
      product.slug,
      value,
      product.variants.map((v) => v.sku),
    );
  function edit(v?: Variant) {
    setEditing(v);
    setName(v?.name ?? "");
    setSku(v?.sku);
    setColor(v?.attributes.color ?? "");
    setSize(v?.attributes.size ?? "");
    setBulk(false);
    setRows([]);
    dirty(false);
  }
  async function save(list: Proposal[]) {
    let count = 0;
    for (const proposal of list) {
      const saved = await action.execute<Variant>({
        path: editing ? "/admin/variants/" + editing.id : path,
        method: editing ? "PATCH" : "POST",
        body: proposal,
        batch: count + 1 < list.length ? "more" : "last",
      });
      if (!saved) {
        if (bulk) setNotice(count + " saved in this attempt. Review remaining combinations.");
        return;
      }
      count++;
      if (bulk) setRows(list.slice(count));
    }
    edit();
    setNotice(count + " saved.");
  }
  return (
    <div className="space-y-5">
      <Card className="space-y-4">
        <h2 className="text-xl font-bold">Variants</h2>
        {product.variants.map((v) => {
          const photo =
            product.images.find((img) => img.variant_id === v.id) ??
            product.images.find((img) => !img.variant_id);
          return (
            <div
              key={v.id}
              className="flex flex-wrap items-center gap-3 rounded-lg border border-line p-3 text-sm"
            >
              {photo && (
                <Image
                  unoptimized
                  src={photo.image_url}
                  alt=""
                  width={56}
                  height={56}
                  className="h-14 w-14 rounded object-cover"
                />
              )}
              <div className="flex-1">
                <strong>{v.name}</strong>
                <p>{v.sku}</p>
                <p className="text-muted">
                  {Object.entries(v.attributes)
                    .map(([k, v]) => k + " · " + v)
                    .join(" / ")}
                </p>
              </div>
              <Status value={v.is_active} />
              {manage && (
                <>
                  <Button variant="outline" disabled={action.pending} onClick={() => edit(v)}>
                    Edit
                  </Button>
                  <Button
                    variant="ghost"
                    disabled={action.pending}
                    onClick={() =>
                      void action.execute({
                        path: "/admin/variants/" + v.id,
                        method: "PATCH",
                        body: { is_active: !v.is_active },
                        confirm: v.is_active
                          ? "Deactivate this variant? Existing orders are retained."
                          : undefined,
                      })
                    }
                  >
                    {v.is_active ? "Deactivate" : "Reactivate"}
                  </Button>
                </>
              )}
            </div>
          );
        })}
        {manage && (
          <fieldset className="space-y-3" disabled={action.pending} onChange={() => dirty(true)}>
            {!product.variants.length && (
              <div>
                <p className="mb-2 text-sm">No colours or sizes for customers to choose?</p>
                <Button
                  variant="outline"
                  onClick={() => void save([{ name: "Default", sku: auto("standard"), attributes: {} }])}
                >
                  Set up a simple product
                </Button>
              </div>
            )}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-bold">
                {editing ? "Edit " + editing.name : bulk ? "Generate combinations" : "Add an option"}
              </h3>
              {!editing && (
                <Button
                  variant="outline"
                  onClick={() => {
                    setBulk(!bulk);
                    setRows([]);
                    setNotice("");
                  }}
                >
                  {bulk ? "One at a time" : "Create multiple variants"}
                </Button>
              )}
            </div>
            <form
              className="grid gap-3 sm:grid-cols-2"
              onSubmit={(event) => {
                event.preventDefault();
                if (bulk) {
                  const proposed = combinations(product.slug, color, size, product.variants);
                  setRows(proposed);
                  setNotice(proposed.length ? "Review proposed names and SKUs." : "No new combinations.");
                  return;
                }
                const attributes = { ...editing?.attributes };
                delete attributes.color;
                delete attributes.size;
                if (color.trim()) attributes.color = color.trim();
                if (size.trim()) attributes.size = size.trim();
                void save([
                  {
                    name: (name || suggested).trim(),
                    sku: (sku ?? auto(name || suggested)).trim(),
                    attributes,
                  },
                ]);
              }}
            >
              <Field
                label={bulk ? "Colours, comma separated" : "Colour (optional)"}
                name="color"
                value={color}
                onChange={(e) => {
                  setColor(e.target.value);
                  setRows([]);
                }}
              />
              <Field
                label={bulk ? "Sizes or capacities, comma separated" : "Size or capacity (optional)"}
                name="size"
                value={size}
                onChange={(e) => {
                  setSize(e.target.value);
                  setRows([]);
                }}
              />
              {!bulk && (
                <>
                  <Field
                    name="name"
                    errors={action.fields}
                    label="Variant name"
                    required
                    maxLength={200}
                    value={name || suggested}
                    onChange={(e) => setName(e.target.value)}
                  />
                  <Field
                    name="sku"
                    errors={action.fields}
                    label="SKU"
                    required
                    maxLength={100}
                    value={sku ?? auto(name || suggested)}
                    onChange={(e) => setSku(e.target.value)}
                  />
                </>
              )}
              <Button type="submit">
                {bulk ? "Review combinations" : editing ? "Save changes" : "Add variant"}
              </Button>
              <Button type="button" variant="outline" onClick={() => edit()}>
                Clear edits
              </Button>
            </form>
            {!!rows.length && (
              <form
                className="space-y-3"
                onSubmit={(event) => {
                  event.preventDefault();
                  void save(rows);
                }}
              >
                {rows.map((row, i) => (
                  <div key={JSON.stringify(row.attributes)} className="flex flex-wrap items-end gap-2">
                    {(["name", "sku"] as const).map((key) => (
                      <Field
                        key={key}
                        name={key}
                        errors={i === 0 ? action.fields : undefined}
                        label={key === "sku" ? "SKU" : Object.values(row.attributes).join(" / ")}
                        required
                        value={row[key]}
                        onChange={(e) =>
                          setRows(rows.map((r, j) => (i === j ? { ...r, [key]: e.target.value } : r)))
                        }
                      />
                    ))}
                    <Button
                      type="button"
                      variant="ghost"
                      onClick={() => setRows(rows.filter((r) => r !== row))}
                    >
                      Remove
                    </Button>
                  </div>
                ))}
                <Button>Save {rows.length} variants</Button>
              </form>
            )}
          </fieldset>
        )}
        <p role="status">{action.pending ? "Saving…" : notice}</p>
        <ErrorNotice error={action.error} />
      </Card>
      {images && <ProductImages product={product} />}
    </div>
  );
}
