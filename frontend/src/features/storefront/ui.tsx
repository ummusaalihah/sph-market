"use client";
import { Add, ShoppingArea, Sheet, eligible, useClock } from "./shopping";
import { Footer, CategoryBrowser } from "./discovery";
import { useStoreConfig, botUrl, requestUrl } from "./store-config";
import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ShoppingBag, PackageSearch, Search, ArrowRight, X } from "lucide-react";
import { useState, Suspense, useRef, useEffect } from "react";
import { Button } from "@/components/ui/button";
import { lowestOffer, type Product, type ProductDetail, type ProductImage } from "./contracts";
import { useCart } from "./cart-context";
import { usePublicQuery } from "./api";
import { kobo } from "./journey";
function SearchBar() {
  const params = useSearchParams(),
    path = usePathname(),
    router = useRouter();
  const term = path === "/shop" ? (params.get("search") ?? "") : "";
  const [value, set] = useState(term),
    timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => {
    set(term);
    return () => clearTimeout(timer.current);
  }, [term, path]);
  function search(text: string) {
    clearTimeout(timer.current);
    const next = new URLSearchParams(path === "/shop" ? params.toString() : "");
    next.delete("offset");
    if (text.trim()) next.set("search", text.trim());
    else next.delete("search");
    const destination = "/shop?" + next;
    if (path === "/shop") router.replace(destination, { scroll: false });
    else router.push(destination);
  }
  return (
    <form
      role="search"
      onSubmit={(e) => {
        e.preventDefault();
        search(value);
      }}
      className="order-last flex w-full items-center gap-2 rounded-lg border border-[var(--border)] bg-white px-3 md:order-none md:w-auto md:flex-1"
    >
      <input
        type="search"
        aria-label="Search products"
        placeholder="Search products"
        className="min-w-0 flex-1 py-2.5 outline-none"
        value={value}
        onChange={(e) => {
          const v = e.target.value;
          set(v);
          clearTimeout(timer.current);
          if (path === "/shop") timer.current = setTimeout(() => search(v), 350);
        }}
      />
      {value && (
        <button
          type="button"
          aria-label="Clear search"
          onClick={() => {
            set("");
            search("");
          }}
        >
          <X size={18} />
        </button>
      )}
      <button aria-label="Search">
        <Search size={20} />
      </button>
    </form>
  );
}
export function StoreShell({ children }: { children: React.ReactNode }) {
  const config = useStoreConfig(),
    [drawer, open] = useState(false);
  const { lines, ready } = useCart(),
    path = usePathname();
  useEffect(() => {
    open(false);
  }, [path]);
  const bot = botUrl(config.data);
  const custom = requestUrl(config.data) ?? "/faq#custom";
  const header = useRef<HTMLElement>(null);
  useEffect(() => {
    const node = header.current;
    if (!node || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      node.parentElement?.style.setProperty("--nav-height", node.offsetHeight + "px");
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  const nav = [
    ["/shop", "Shop"],
    ["/my-orders", "My Orders"],
    ["/categories", "Categories"],
    [custom, "Custom requests"],
  ];
  return (
    <div
      className="storefront min-h-screen"
      style={Object.fromEntries(
        Object.entries(config.data?.palette ?? {})
          .filter(([, value]) => /^#[a-f0-9]{6}$/i.test(value))
          .map(([key, value]) => ["--" + key, value]),
      )}
    >
      <header ref={header} className="sticky top-0 z-30 border-b bg-[var(--canvas)] border-[var(--border)]">
        <StoreContainer className="flex flex-wrap items-center gap-x-3 gap-y-2 py-3 sm:gap-x-4 lg:gap-x-6">
          <Link
            href="/"
            className="mr-auto text-base min-[375px]:text-xl font-black tracking-tight sm:text-2xl"
          >
            SPH <span className="text-[var(--highlight)]">Market</span>
          </Link>
          <Suspense>
            <SearchBar />
          </Suspense>
          {nav.map(([url, label], i) => (
            <Link
              key={url}
              aria-current={path === url ? "page" : undefined}
              href={url} target={url.startsWith("https://")?"_blank":undefined} rel="noopener noreferrer"
              className={
                (i >= 2 ? "hidden xl:block " : i === 1 ? "hidden sm:block " : "hidden min-[350px]:block ") +
                "text-sm font-bold aria-current:text-[var(--highlight)]"
              }
            >
              {label}
            </Link>
          ))}
          <button className="text-sm font-bold xl:hidden" onClick={() => open(true)}>
            Categories
          </button>
          {drawer && (
            <Sheet title="Categories" close={() => open(false)}>
              <div
                className="p-4"
                onClick={(e) => {
                  if ((e.target as HTMLElement).closest("a")) open(false);
                }}
              >
                <Link className="block py-2 underline min-[350px]:hidden" href="/shop">
                  Shop
                </Link>
                <Link className="block py-2 underline" href={custom} target={custom.startsWith("https://")?"_blank":undefined} rel="noopener noreferrer">
                  Custom requests
                </Link>
                {bot && (
                  <a className="block py-2 underline lg:hidden" href={bot} target="_blank" rel="noopener noreferrer">
                    WhatsApp
                  </a>
                )}
                <Link href="/my-orders" className="mb-3 block underline">
                  My Orders
                </Link>
                <CategoryBrowser drawer />
              </div>
            </Sheet>
          )}
          {bot && (
            <a className="hidden text-sm font-bold lg:block" href={bot} target="_blank" rel="noopener noreferrer">
              WhatsApp
            </a>
          )}
          <Link
            href="/cart"
            className="flex items-center gap-1 rounded-full bg-[var(--primary)] px-3 py-2 text-sm text-white"
          >
            <ShoppingBag size={17} />
            <span className="sr-only">Cart</span>
            <span
              className="rounded-full bg-[var(--secondary)] px-1.5 font-bold text-[var(--accentInk)]"
              aria-live="polite"
            >
              {ready ? lines.reduce((n, l) => n + l.quantity, 0) : "…"}
            </span>
          </Link>
        </StoreContainer>
      </header>
      <ShoppingArea
        active={path === "/" || path === "/shop" || path.startsWith("/shop/") || path === "/categories"}
      >
        {children}
      </ShoppingArea>
      <Footer />
    </div>
  );
}
export function StoreContainer({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return <div className={`mx-auto max-w-7xl px-4 sm:px-6 ${className}`}>{children}</div>;
}
export function StoreError({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-900">
      <p>{message}</p>
      {retry && (
        <Button type="button" className="mt-3" variant="outline" onClick={retry}>
          Try again
        </Button>
      )}
    </div>
  );
}
export function StoreEmpty({
  title,
  text,
  href,
  action,
}: {
  title: string;
  text: string;
  href?: string;
  action?: string;
}) {
  return (
    <div className="rounded-2xl border border-[var(--border)] bg-white px-6 py-14 text-center">
      <PackageSearch className="mx-auto text-[var(--muted)]" size={40} />
      <h2 className="mt-4 text-xl font-bold">{title}</h2>
      <p className="mx-auto mt-2 max-w-md text-sm text-[var(--muted)]">{text}</p>
      {href && (
        <Link href={href} className="mt-5 inline-flex items-center gap-2 font-semibold text-[var(--hover)]">
          {action ?? "Shop products"}
          <ArrowRight size={16} />
        </Link>
      )}
    </div>
  );
}
export function StoreLoading() {
  return (
    <div role="status" className="rounded-xl bg-white p-8 text-sm text-[var(--muted)]">
      Loading…
    </div>
  );
}
export function MoneyText({ value }: { value: string | null | undefined }) {
  return (
    <>
      {value
        ? new Intl.NumberFormat("en-NG", { style: "currency", currency: "NGN" }).format(Number(value))
        : "Price on request"}
    </>
  );
}
export function offerLabel(type: string) {
  return type === "in_stock"
    ? "Available now"
    : type === "preorder"
      ? "Preorder"
      : type === "moq"
        ? "Group buy"
        : type;
}

export function Photo({
  src,
  alt,
  className = "",
  onFail,
}: {
  src?: string;
  alt: string;
  className?: string;
  onFail?: () => void;
}) {
  const [broken, set] = useState("");
  return (
    <div className={"relative overflow-hidden bg-[var(--mint)] " + className}>
      {src && broken !== src ? (
        <Image
          fill
          unoptimized
          src={src}
          alt={alt}
          className="object-cover"
          onError={() => {
            set(src);
            onFail?.();
          }}
        />
      ) : (
        <div className="absolute inset-0 grid place-items-center">
          <ShoppingBag aria-label="Photo unavailable" className="text-[var(--muted)]" />
        </div>
      )}
    </div>
  );
}
export function ProductPhoto({
  images,
  name,
  variantId,
  className,
}: {
  images: ProductImage[];
  name: string;
  variantId?: string;
  className?: string;
}) {
  const image =
    images.find((i) => i.variant_id === variantId) ?? images.find((i) => !i.variant_id) ?? images[0];
  return <Photo src={image?.image_url} alt={image?.alt_text || name} className={className} />;
}
export const grid = "grid grid-cols-2 gap-3 sm:gap-5 md:grid-cols-3 xl:grid-cols-4";
export function ProductCard({
  item,
  filters = new URLSearchParams(),
}: {
  item: Product;
  filters?: URLSearchParams;
}) {
  const detail = usePublicQuery<ProductDetail>(
    ["product", item.slug],
    "/products/" + encodeURIComponent(item.slug),
  );
  const now = useClock();
  const offers = (detail.isError ? [] : (detail.data?.offers ?? []))
    .filter((o) => eligible(o, now))
    .filter(
      (o) =>
        (!filters.get("purchase_type") || filters.get("purchase_type") === o.purchase_type) &&
        (!filters.get("qualification_mode") ||
          filters.get("qualification_mode") === o.moq_qualification_mode) &&
        (!filters.get("min_price") || kobo(o.selling_price) >= kobo(filters.get("min_price")!)) &&
        (!filters.get("max_price") || kobo(o.selling_price) <= kobo(filters.get("max_price")!)),
    );
  const offer = lowestOffer(offers);
  const url =
    "/shop/" + encodeURIComponent(item.slug) + (offer ? "?offer=" + encodeURIComponent(offer.id) : "");
  const p = detail.data;
  return (
    <article className="shop-product relative flex min-w-0 flex-col overflow-hidden rounded-xl border bg-white">
      <Link
        href={url}
        aria-label={item.name}
        className="after:absolute after:inset-0 after:z-10 focus-visible:outline-offset-[-3px]"
      >
        <ProductPhoto
          name={item.name}
          images={p?.images ?? []}
          variantId={offer?.variant_id}
          className="aspect-[5/4]"
        />
      </Link>
      {p && offer && <Add p={p} offers={offers} />}
      <div className="min-w-0 px-2 py-2 sm:px-3 sm:py-2.5">
        <h3 className="sr-only sm:not-sr-only sm:truncate sm:text-sm sm:font-medium">{item.name}</h3>
        <strong className="block break-words text-sm tabular-nums sm:text-base">
          {offer ? (
            <>
              {offers.some((o) => kobo(o.selling_price) !== kobo(offer.selling_price)) ? "From " : ""}
              <MoneyText value={offer.selling_price} />
            </>
          ) : detail.isPending ? (
            "Checking…"
          ) : detail.isError ? (
            <button className="relative z-20" onClick={() => void detail.refetch()}>
              Retry availability
            </button>
          ) : p?.offers.some((o) => o.closes_at && Date.parse(o.closes_at) <= now) ? (
            "Closed"
          ) : (
            "Unavailable"
          )}
        </strong>
      </div>
    </article>
  );
}
