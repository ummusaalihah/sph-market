"use client";
import { CustomRequest, Recent } from "@/features/storefront/discovery";
import Link from "next/link";
import { useState } from "react";
import { useQueries } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import {
  StoreContainer,
  StoreError,
  StoreEmpty,
  StoreLoading,
  ProductCard,
  Photo,
  grid,
} from "@/features/storefront/ui";
import { publicRequest, usePublicQuery } from "@/features/storefront/api";
import type { Page, Product, ProductDetail, Category } from "@/features/storefront/contracts";
const tabs = [
  ["", "All finds"],
  ["in_stock", "Available now"],
  ["preorder", "Preorders"],
  ["moq", "Group buys"],
];
function Shelves({ exclude }: { exclude: Product[] }) {
  const sections = useQueries({
    queries: tabs.slice(1).map(([key]) => ({
      queryKey: ["public", "shelf", key],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        publicRequest<Page<Product>>("/products?availability=available&limit=12&purchase_type=" + key, {
          signal,
        }),
    })),
  });
  const used = new Set(exclude.map((p) => p.id));
  return sections.map((query, index) => {
    const [key, label] = tabs[index + 1];
    const matches = query.data?.items.filter((p) => !used.has(p.id)).slice(0, 4) ?? [];
    if (query.isError)
      return (
        <StoreError
          key={key}
          message={"Couldn’t load " + label.toLowerCase() + "."}
          retry={() => void query.refetch()}
        />
      );
    if (!matches.length) return null;
    matches.forEach((p) => used.add(p.id));
    return (
      <section key={key} className="mt-9">
        <Link
          className="mb-4 flex items-center gap-2 text-2xl font-black"
          href={"/shop?availability=available&purchase_type=" + key}
        >
          {label} <ArrowRight size={20} />
        </Link>
        <div className={grid}>
          {matches.map((p) => (
            <ProductCard key={p.id} item={p} filters={new URLSearchParams({ purchase_type: key })} />
          ))}
        </div>
      </section>
    );
  });
}
export default function Home() {
  const [type, set] = useState(""),
    [failed, skip] = useState<string[]>([]);
  const list = usePublicQuery<Page<Product>>(
    ["latest"],
    "/products?availability=available&limit=12&sort=newest",
  );
  const categories = usePublicQuery<Category[]>(["categories"], "/categories");
  const products = useQueries({
    queries: (list.data?.items ?? []).map((p) => ({
      queryKey: ["public", "product", p.slug],
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        publicRequest<ProductDetail>("/products/" + encodeURIComponent(p.slug), { signal }),
      staleTime: 30000,
    })),
  });
  const items = products.flatMap((q) => (q.data?.offers.length ? [q.data] : []));
  const featured = items.flatMap((p) =>
    p.images
      .filter(
        (i) =>
          !failed.includes(i.image_url) &&
          (!i.variant_id || p.offers.some((o) => o.variant_id === i.variant_id)),
      )
      .map((i) => ({ p, i })),
  )[0];
  const large = (list.data?.total ?? 0) > 12;
  return (
    <>
      <section className="bg-gradient-to-r from-[var(--mint)] to-[var(--peach)]">
        <StoreContainer className="flex items-center justify-between gap-5 py-6 md:py-9">
          <div className="max-w-xl">
            <h1 className="text-3xl font-black leading-tight md:text-5xl">
              Find it. Love it. <span className="block text-[var(--highlight)]">Make it yours.</span>
            </h1>
            <p className="my-4 max-w-md text-sm sm:text-base">
              Shop ready stock, reserve a preorder or join a group buy. Collect when ready.
            </p>
            <Link
              href="/shop"
              className="inline-flex items-center gap-4 rounded-lg bg-[var(--primary)] px-5 py-3 font-bold text-white"
            >
              Shop all <ArrowRight size={18} />
            </Link>
          </div>
          {featured && (
            <Link
              className="relative hidden w-[44%] overflow-hidden rounded-xl md:block"
              href={"/shop/" + featured.p.slug}
            >
              <Photo
                className="shop-fit h-52"
                src={featured.i.image_url}
                alt={featured.i.alt_text || featured.p.name}
                onFail={() => skip((old) => [...old, featured.i.image_url])}
              />
              <span className="block bg-[var(--primary)] p-3 font-bold text-white">{featured.p.name} →</span>
            </Link>
          )}
        </StoreContainer>
      </section>
      <StoreContainer>
        <div className="my-6 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-2xl font-black">{large ? "New arrivals" : "Shop the collection"}</h2>
          {!large && (
            <div className="flex w-full gap-1 overflow-x-auto pb-1 sm:w-auto">
              {tabs.map(([key, label]) => (
                <button
                  className="shrink-0 rounded-full border border-[var(--border)] px-2 py-2 text-xs sm:px-3 sm:text-sm aria-pressed:bg-[var(--primary)] aria-pressed:text-white"
                  key={key}
                  aria-pressed={key === type}
                  onClick={() => set(key)}
                >
                  {label}
                </button>
              ))}
            </div>
          )}
        </div>
        {products.some((q) => q.isError) && (
          <StoreError
            message="Some products could not be loaded."
            retry={() =>
              products.forEach((q) => {
                if (q.isError) void q.refetch();
              })
            }
          />
        )}
        {list.isError ? (
          <StoreError
            message="We couldn’t load the collection."
            retry={() => {
              void list.refetch();
              products.forEach((q) => {
                if (q.isError) void q.refetch();
              });
            }}
          />
        ) : list.isPending || (!items.length && products.some((q) => q.isPending)) ? (
          <StoreLoading />
        ) : items.some((p) => !type || p.offers.some((o) => o.purchase_type === type)) ? (
          <div className={items.length === 3 ? grid.replace("xl:grid-cols-4", "") : grid}>
            {items
              .filter((p) => !type || p.offers.some((o) => o.purchase_type === type))
              .slice(0, large ? 4 : 12)
              .map((p) => (
                <ProductCard key={p.id} item={p} filters={new URLSearchParams({ purchase_type: type })} />
              ))}
          </div>
        ) : products.some((q) => q.isError || q.isPending) ? null : (
          <StoreEmpty
            title="No products available here yet"
            text="Check back for new arrivals or explore the shop."
            href="/shop"
            action="Explore products"
          />
        )}
        {large && items.length >= 4 && <Shelves exclude={items.slice(0, 4)} />}
        <div className="my-8 flex flex-wrap gap-3">
          {categories.isError && (
            <StoreError message="Categories unavailable." retry={() => void categories.refetch()} />
          )}
          {categories.data
            ?.filter((c) => c.featured && c.product_count > 0)
            .slice(0, 8)
            .map((c) => {
              const img = items.find((p) => p.category_id === c.id && p.images.length)?.images[0];
              return (
                <Link
                  key={c.id}
                  href={"/shop?category=" + encodeURIComponent(c.slug)}
                  className="flex items-center gap-3 rounded-lg bg-[var(--peach)] p-2 pr-4 font-bold"
                >
                  <Photo src={c.image_url ?? img?.image_url} alt="" className="size-12 shrink-0 rounded" />
                  {c.name}
                </Link>
              );
            })}
          <Link className="self-center font-bold underline" href="/categories">
            View all categories
          </Link>
        </div>
        <Recent exclude={items.map((p) => p.slug)} />
        <div className="grid gap-4 md:grid-cols-3">
          {tabs.slice(1).map(([key, label], i) => (
            <Link
              key={key}
              className={["bg-[var(--mint)]", "bg-[var(--mint)]", "bg-[var(--peach)]"][i] + " rounded-xl p-5"}
              href={"/shop?availability=available&purchase_type=" + key}
            >
              <strong>{label} →</strong>
              <p className="mt-2 text-sm">
                {
                  [
                    "Pay in full and wait for your pickup notice.",
                    "Reserve before the deadline. Check the estimated arrival.",
                    "Pooled orders count together. Check the goal and deadline.",
                  ][i]
                }
              </p>
            </Link>
          ))}
        </div>
        <CustomRequest />
        <a href="#help" className="mt-5 inline-block underline">
          Payment, refunds and collection
        </a>
      </StoreContainer>
    </>
  );
}
