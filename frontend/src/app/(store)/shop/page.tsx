"use client";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { SlidersHorizontal, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { usePublicQuery } from "@/features/storefront/api";
import { ProductCard, StoreContainer, StoreEmpty, StoreError, StoreLoading } from "@/features/storefront/ui";
import type { Category, Page, Product } from "@/features/storefront/contracts";

const pageSize = 12;
const filterKeys = ["search", "category", "purchase_type", "availability", "min_price", "max_price", "sort"] as const;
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
  const select = (label: string, key: string, options: [string, string][]) => <label className="block text-sm font-medium">{label}<select aria-label={label} className="mt-1 w-full rounded-lg border border-[#cdd9d0] bg-white px-3 py-2.5" value={query.get(key) ?? ""} onChange={event => go({ [key]: event.target.value })}>{options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></label>;
  return <StoreContainer className="py-7 sm:py-10"><div className="flex flex-wrap items-end justify-between gap-3"><div><p className="text-xs font-bold uppercase tracking-widest text-[#38776b]">The catalogue</p><h1 className="mt-1 text-3xl font-black sm:text-4xl">Find your next purchase</h1></div>{products.data && <p className="text-sm text-[#62706d]">{products.data.total} products</p>}</div><div id="search" className="relative mt-5 max-w-2xl"><Search className="absolute left-3 top-3 text-[#62706d]" size={19} /><Input type="search" aria-label="Search products" placeholder="Search products" className="pl-10" value={draft} onChange={event => setDraft(event.target.value)} /></div><div className="mt-5 grid gap-6 lg:grid-cols-[220px_1fr]"><aside><details className="rounded-xl border border-[#dce4da] bg-white p-4"><summary className="flex cursor-pointer items-center gap-2 font-bold"><SlidersHorizontal size={18} /> Filters</summary><div className="mt-4 space-y-4">{select("Category", "category", [["", "All categories"], ...(categories.data ?? []).map(item => [item.slug, item.name] as [string, string])])}{select("Purchase type", "purchase_type", [["", "All types"], ["in_stock", "Available stock"], ["preorder", "Preorder"], ["moq", "Group purchase"]])}{select("Availability", "availability", [["", "Any availability"], ["available", "Available to order"], ["unavailable", "Unavailable"]])}<div className="grid grid-cols-2 gap-2"><label className="text-sm font-medium">Min price<Input className="mt-1" type="number" min="0" step="0.01" placeholder="₦" defaultValue={query.get("min_price") ?? ""} key={`min-${query.get("min_price")}`} onBlur={event => go({ min_price: event.target.value })} /></label><label className="text-sm font-medium">Max price<Input className="mt-1" type="number" min="0" step="0.01" placeholder="₦" defaultValue={query.get("max_price") ?? ""} key={`max-${query.get("max_price")}`} onBlur={event => go({ max_price: event.target.value })} /></label></div>{select("Sort by", "sort", [["", "Newest"], ["price_asc", "Price: low to high"], ["price_desc", "Price: high to low"]])}{active && <button className="text-sm font-semibold text-[#176b62] underline" onClick={() => { setDraft(""); router.replace("/shop"); }}>Clear all filters</button>}</div></details></aside><div>{products.isPending ? <StoreLoading /> : products.isError ? <StoreError message="Could not load products. Check your connection and try again." retry={() => void products.refetch()} /> : products.data?.items.length ? <><div className="grid grid-cols-2 gap-3 sm:gap-5 md:grid-cols-3 xl:grid-cols-4">{products.data.items.map(item => <ProductCard key={item.id} item={item} purchaseType={(query.get("purchase_type") as "in_stock" | "preorder" | "moq" | null) ?? undefined} />)}</div><div className="mt-8 flex items-center justify-between gap-2 text-sm"><span>{offset + 1}–{Math.min(offset + products.data.items.length, products.data.total)} of {products.data.total}</span><div className="flex gap-2"><Button variant="outline" disabled={offset === 0} onClick={() => go({ offset: String(Math.max(0, offset - pageSize)) })}>Previous</Button><Button variant="outline" disabled={offset + pageSize >= products.data.total} onClick={() => go({ offset: String(offset + pageSize) })}>Next</Button></div></div></> : <StoreEmpty title={active ? "No matches found" : "Nothing to shop yet"} text={active ? "Try changing or clearing your filters." : "Please check back soon."} href={active ? "/shop" : undefined} action="Clear filters" />}</div></div></StoreContainer>;
}
export default function ShopPage() { return <Suspense fallback={<StoreLoading />}><Catalogue /></Suspense>; }
