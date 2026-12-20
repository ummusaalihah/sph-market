"use client";
import { CustomRequest } from "@/features/storefront/discovery";
import { Suspense, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { ChevronDown, SlidersHorizontal } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  StoreContainer,
  StoreError,
  StoreEmpty,
  StoreLoading,
  ProductCard,
  grid,
} from "@/features/storefront/ui";
import { usePublicQuery } from "@/features/storefront/api";
import type { Page, Product, Category } from "@/features/storefront/contracts";
const types = [
  ["", "All"],
  ["in_stock", "Available now"],
  ["preorder", "Preorders"],
  ["moq", "Group buys"],
];
function Catalogue() {
  const query = useSearchParams(),
    router = useRouter(),
    [expanded, setExpanded] = useState(false);
  const params = new URLSearchParams();
  const keys = [
    "category",
    "search",
    "purchase_type",
    "availability",
    "min_price",
    "max_price",
    "sort",
    "qualification_mode",
  ];
  keys.forEach((k) => {
    const v = query.get(k);
    if (v) params.set(k, v);
  });
  const offset = Math.max(0, Math.trunc(Number(query.get("offset"))) || 0),
    size = 12;
  const path = "/products?" + params + "&offset=" + offset + "&limit=" + size;
  const list = usePublicQuery<Page<Product>>(["catalogue", path], path),
    categories = usePublicQuery<Category[]>(["categories"], "/categories");
  const currentCategory = categories.data?.find((c) => c.slug === params.get("category"));
  function go(values: Record<string, string>) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(values))
      if (v) next.set(k, v);
      else next.delete(k);
    if ("purchase_type" in values && values.purchase_type !== "moq") next.delete("qualification_mode");
    if (values.qualification_mode) next.set("purchase_type", "moq");
    router.push("/shop?" + next, { scroll: "offset" in values });
  }
  function select(k: string, label: string, opts: string[][]) {
    return (
      <label className="block text-sm font-bold">
        {label}
        <select
          className="mt-1 block w-full rounded-md border border-stone-300 bg-white p-2 font-normal"
          value={params.get(k) ?? ""}
          onChange={(e) => go({ [k]: e.target.value })}
        >
          {opts.map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </select>
      </label>
    );
  }
  const count = keys.filter((key) => key !== "sort" && key !== "search" && params.has(key)).length;
  const filters = (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4 [&>label]:min-w-0">
      {select("category", "Category", [
        ["", "All categories"],
        ...(categories.data?.map((c) => [c.slug, c.name]) ?? []),
      ])}
      {select("purchase_type", "Purchase type", types)}
      {select("qualification_mode", "Group goal", [
        ["", "Any"],
        ["pooled", "Pooled"],
        ["single_buyer", "Individual"],
      ])}
      {select("availability", "Availability", [
        ["", "Any"],
        ["available", "Available"],
        ["unavailable", "Unavailable"],
      ])}
      <form
        key={params.toString()}
        className="grid items-end gap-3 sm:col-span-2 sm:grid-cols-[1fr_1fr_auto] [&>label]:min-w-0"
        onSubmit={(e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          go({ min_price: String(form.get("min_price")), max_price: String(form.get("max_price")) });
        }}
      >
        {["min_price", "max_price"].map((k, i) => (
          <label className="block text-sm font-bold" key={k}>
            {i ? "Maximum" : "Minimum"} price (₦)
            <input
              type="number"
              min="0"
              step="0.01"
              className="mt-1 w-full rounded-md border border-stone-300 bg-white p-2"
              name={k}
              defaultValue={params.get(k) ?? ""}
            />
          </label>
        ))}
        <Button variant="outline">Apply prices</Button>
      </form>
      <button onClick={() => router.push("/shop")} className="self-end justify-self-start py-2 underline">
        Clear all
      </button>
    </div>
  );
  return (
    <StoreContainer className="py-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-3xl font-black">
          {currentCategory?.name ?? "Shop"}{" "}
          <span className="text-base font-normal" aria-live="polite">
            {list.data && list.data.total + " results"}
          </span>
        </h1>
        {currentCategory?.description && <p>{currentCategory.description}</p>}
        {select("sort", "Sort", [
          ["", "Newest"],
          ["price_asc", "Price low to high"],
          ["price_desc", "Price high to low"],
        ])}
      </div>
      <div className="my-5 flex flex-wrap gap-2">
        <button
          className="flex items-center gap-2 rounded-full border border-[var(--primary)] px-4 py-2 text-sm font-bold aria-expanded:bg-[var(--mint)]"
          aria-expanded={expanded}
          aria-controls="shop-filters"
          onClick={() => setExpanded(!expanded)}
        >
          <SlidersHorizontal aria-hidden size={16} />
          Filters{count > 0 ? " (" + count + ")" : ""}
          <ChevronDown aria-hidden size={17} className={expanded ? "rotate-180" : ""} />
        </button>
        {types.map(([v, l]) => (
          <button
            className="rounded-full border border-stone-300 px-3 py-2 text-sm font-bold aria-pressed:bg-[var(--primary)] aria-pressed:text-white"
            aria-pressed={(params.get("purchase_type") ?? "") === v}
            key={v}
            onClick={() => go({ purchase_type: v })}
          >
            {l}
          </button>
        ))}
      </div>
      <section
        id="shop-filters"
        aria-label="Filters"
        hidden={!expanded}
        className="mb-5 rounded-xl border bg-white p-4"
      >
        {filters}
      </section>
      <div>
        {params.size > 0 && (
          <div className="mb-4 flex flex-wrap gap-2">
            {Array.from(params).map(([k, v]) => (
              <button
                className="rounded bg-[var(--peach)] px-2 py-1 text-xs"
                key={k}
                onClick={() => go({ [k]: "" })}
              >
                {k.replaceAll("_", " ")} · {v.replaceAll("_", " ")} ×
              </button>
            ))}
            <button className="text-sm underline" onClick={() => router.push("/shop")}>
              Clear all
            </button>
          </div>
        )}
        {list.isPending ? (
          <StoreLoading />
        ) : list.isError ? (
          <StoreError message="Check your filters and try again." retry={() => void list.refetch()} />
        ) : !list.data.items.length ? (
          <>
            <StoreEmpty
              title="No matches"
              text="Try a broader search or clear your filters."
              href="/shop"
              action="Clear all"
            />
            <CustomRequest />
          </>
        ) : (
          <>
            <div className={grid}>
              {list.data.items.map((p) => (
                <ProductCard key={p.id} item={p} filters={params} />
              ))}
            </div>
            {list.data.total > size && (
              <div className="mt-5 flex items-center justify-center gap-4">
                <Button disabled={!offset} onClick={() => go({ offset: String(Math.max(0, offset - size)) })}>
                  Previous
                </Button>
                {Math.floor(offset / size) + 1} / {Math.ceil(list.data.total / size)}
                <Button
                  disabled={offset + size >= list.data.total}
                  onClick={() => go({ offset: String(offset + size) })}
                >
                  Next
                </Button>
              </div>
            )}
          </>
        )}
      </div>
    </StoreContainer>
  );
}
export default function Shop() {
  return (
    <Suspense fallback={<StoreLoading />}>
      <Catalogue />
    </Suspense>
  );
}
