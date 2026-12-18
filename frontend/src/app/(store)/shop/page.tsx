"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { Search, SlidersHorizontal, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { usePublicQuery } from "@/features/storefront/api";
import { ProductCard, StoreContainer, StoreEmpty, StoreError, StoreLoading } from "@/features/storefront/ui";
import type { Category, Page, Product } from "@/features/storefront/contracts";

const pageSize = 12;
const filterKeys = ["search", "category", "purchase_type", "availability", "min_price", "max_price", "sort"] as const;
const purchaseTabs = [
  ["", "All finds"], ["in_stock", "Available now"], ["preorder", "Preorders"], ["moq", "Group buys"],
] as const;
function Catalogue() {
  const router = useRouter();
  const query = useSearchParams();
  const search = query.get("search") ?? "";
  const [draft, setDraft] = useState(search);
  const offset = Math.max(0, Number(query.get("offset") ?? 0) || 0);
  useEffect(() => setDraft(search), [search]);
  function go(changes: Record<string, string>) {
    const next = new URLSearchParams(query.toString());
    Object.entries(changes).forEach(([key, value]) => value ? next.set(key, value) : next.delete(key));
    if (!("offset" in changes)) next.delete("offset");
    router.replace(`/shop${next.size ? `?${next}` : ""}`);
  }
  useEffect(() => {
    if (draft.trim() === search) return;
    const timer = window.setTimeout(() => go({ search: draft.trim() }), 350);
    return () => window.clearTimeout(timer);
    // Navigation replaces the query object; only the typed text and current search term matter.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft, search]);
  const params = new URLSearchParams({ limit: String(pageSize), offset: String(offset) });
  filterKeys.forEach(key => { const value = query.get(key); if (value) params.set(key, value); });
  const products = usePublicQuery<Page<Product>>(["products", params.toString()], `/products?${params}`);
  const categories = usePublicQuery<Category[]>(["categories"], "/categories");
  const active = filterKeys.some(key => Boolean(query.get(key)));
  const select = (label: string, key: string, options: [string, string][]) => <label className="block text-sm font-semibold text-[#284a40]">{label}<select aria-label={label} className="mt-2 h-11 w-full rounded-xl border border-[#d0dfd1] bg-white px-3 text-sm text-[#19352f]" value={query.get(key) ?? ""} onChange={event => go({ [key]: event.target.value })}>{options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></label>;
  return <>
    <section className="border-b border-[#dbe5d9] bg-[radial-gradient(circle_at_82%_20%,#f6e3c8,transparent_28%),linear-gradient(120deg,#e8efe4,#f7f6ed)]"><StoreContainer className="py-12 sm:py-16"><p className="text-xs font-bold uppercase tracking-[.22em] text-[#b4703b]">The collection</p><h1 className="mt-3 max-w-2xl text-4xl font-black tracking-tight text-[#113e39] sm:text-6xl">Discover something good.</h1><p className="mt-4 max-w-xl text-base leading-7 text-[#50685d]">From ready-to-go finds to things worth waiting for. Explore real products and choose the way you want to shop.</p><div id="search" className="relative mt-7 max-w-xl"><Search className="absolute left-4 top-3.5 text-[#60776c]" size={20}/><Input type="search" aria-label="Search products" placeholder="What are you looking for?" className="h-12 rounded-full border-[#bed2c0] bg-white pl-12 pr-5 text-sm shadow-sm" value={draft} onChange={event => setDraft(event.target.value)} /></div></StoreContainer></section>
    <StoreContainer className="py-9 sm:py-12"><div className="flex gap-2 overflow-x-auto pb-3" aria-label="Purchase type">{purchaseTabs.map(([value, label]) => <button key={value} type="button" onClick={() => go({ purchase_type: value })} aria-pressed={(query.get("purchase_type") ?? "") === value} className={`shrink-0 rounded-full px-5 py-2.5 text-sm font-bold transition ${(query.get("purchase_type") ?? "") === value ? "bg-[#113e39] text-white" : "border border-[#c9dccb] bg-white text-[#315a4b] hover:border-[#168071]"}`}>{label}</button>)}</div>
      <div className="mt-5 grid gap-8 lg:grid-cols-[240px_1fr]"><aside><details className="rounded-2xl border border-[#dce4da] bg-white p-5 shadow-sm lg:sticky lg:top-36" open><summary className="flex cursor-pointer items-center gap-2 text-base font-bold"><SlidersHorizontal size={18} /> Refine results</summary><div className="mt-5 space-y-5">{select("Category", "category", [["", "All categories"], ...(categories.data ?? []).map(item => [item.slug, item.name] as [string, string])])}{select("Availability", "availability", [["", "Any availability"], ["available", "Available to order"], ["unavailable", "Unavailable"]])}<div className="grid grid-cols-2 gap-2"><label className="text-sm font-semibold">Min price<Input className="mt-2" type="number" min="0" step="0.01" placeholder="₦" defaultValue={query.get("min_price") ?? ""} key={`min-${query.get("min_price")}`} onBlur={event => go({ min_price: event.target.value })} /></label><label className="text-sm font-semibold">Max price<Input className="mt-2" type="number" min="0" step="0.01" placeholder="₦" defaultValue={query.get("max_price") ?? ""} key={`max-${query.get("max_price")}`} onBlur={event => go({ max_price: event.target.value })} /></label></div>{active && <button type="button" className="inline-flex items-center gap-2 text-sm font-bold text-[#126b60] underline underline-offset-4" onClick={() => { setDraft(""); router.replace("/shop"); }}><X size={15}/> Clear filters</button>}</div></details></aside>
        <div><div className="mb-5 flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-xl font-black text-[#173e38]">{query.get("purchase_type") ? purchaseTabs.find(([value]) => value === query.get("purchase_type"))?.[1] ?? "Products" : "All products"}</h2>{products.data && <p className="mt-1 text-sm text-[#60736d]">{products.data.total} {products.data.total === 1 ? "product" : "products"} found</p>}</div><div className="w-full sm:w-52">{select("Sort by", "sort", [["", "Newest"], ["price_asc", "Price: low to high"], ["price_desc", "Price: high to low"]])}</div></div>{products.isPending ? <StoreLoading /> : products.isError ? <StoreError message="Could not load products. Check your connection and try again." retry={() => void products.refetch()} /> : products.data?.items.length ? <><div className="grid grid-cols-2 gap-3 sm:gap-5 md:grid-cols-3">{products.data.items.map(item => <ProductCard key={item.id} item={item} purchaseType={(query.get("purchase_type") as "in_stock" | "preorder" | "moq" | null) ?? undefined} />)}</div><div className="mt-9 flex flex-wrap items-center justify-between gap-3 border-t border-[#dbe5d9] pt-6 text-sm"><span className="font-medium text-[#60736d]">Showing {offset + 1}–{Math.min(offset + products.data.items.length, products.data.total)} of {products.data.total}</span><div className="flex gap-2"><Button variant="outline" disabled={offset === 0} onClick={() => go({ offset: String(Math.max(0, offset - pageSize)) })}>Previous</Button><Button variant="outline" disabled={offset + pageSize >= products.data.total} onClick={() => go({ offset: String(offset + pageSize) })}>Next</Button></div></div></> : <StoreEmpty title={active ? "No matches found" : "Nothing to shop yet"} text={active ? "Try changing or clearing your filters." : "Please check back soon."} href={active ? "/shop" : undefined} action="Clear filters" />}</div></div>
    </StoreContainer>
  </>;
}
export default function ShopPage() { return <Suspense fallback={<StoreLoading />}><Catalogue /></Suspense>; }
