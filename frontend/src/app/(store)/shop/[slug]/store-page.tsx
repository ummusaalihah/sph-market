"use client";
import { CustomRequest, Questions, Remember } from "@/features/storefront/discovery";
import { eligible, useClock } from "@/features/storefront/shopping";
import Link from "next/link";
import { useParams, useSearchParams, useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { useCart } from "@/features/storefront/cart-context";
import { usePublicQuery } from "@/features/storefront/api";
import {
  StoreContainer,
  Photo,
  MoneyText,
  StoreLoading,
  StoreError,
  ProductCard,
  grid,
  offerLabel,
} from "@/features/storefront/ui";
import {
  estimatedLineTotal,
  imagesForVariant,
  offersForVariant,
  type ProductDetail,
  type Page,
  type Product,
  type Category,
} from "@/features/storefront/contracts";
import { buyKey, wat, pickup, kobo } from "@/features/storefront/journey";

export default function Detail() {
  const { slug } = useParams<{ slug: string }>(),
    query = useSearchParams();
  const result = usePublicQuery<ProductDetail>(["product", slug], "/products/" + encodeURIComponent(slug));
  if (result.isError)
    return <StoreError message="Couldn’t load this product." retry={() => void result.refetch()} />;
  return result.data ? (
    <Options key={slug + query.toString()} p={result.data} initial={query.get("offer")} />
  ) : (
    <StoreLoading />
  );
}
function Options({ p, initial }: { p: ProductDetail; initial: string | null }) {
  const now = useClock();
  const { add, lines } = useCart(),
    router = useRouter(),
    dialog = useRef<HTMLDialogElement>(null);
  const [variant, setVariant] = useState(
    (p.offers.find((o) => o.id === initial) ?? p.offers[0])?.variant_id ?? p.variants[0]?.id,
  );
  const [selection, choose] = useState<string|null>(initial ?? p.offers[0]?.id ?? null),
    [imageId, show] = useState(""),
    [qty, setQty] = useState<number | null>(null),
    [notice, say] = useState("");
  const categories = usePublicQuery<Category[]>(["categories"], "/categories");
  const category = categories.data?.find((c) => c.id === p.category_id);
  const related = usePublicQuery<Page<Product>>(
    ["related", category?.slug],
    category
      ? "/products?availability=available&limit=5&category=" + encodeURIComponent(category.slug)
      : null,
  );
  const others = related.data?.items.filter((i) => i.id !== p.id).slice(0, 4);
  const v = p.variants.find((v) => v.id === variant),
    offers = offersForVariant(p, v?.id).filter((offer) => eligible(offer, now)),
    o = selection ? offers.find((o) => o.id === selection) : undefined;
  const images = imagesForVariant(p, v?.id),
    img = images.find((i) => i.id === imageId) ?? images[0];
  const min = o?.min_order_quantity ?? 1,
    max = o?.max_order_quantity ?? 10000,
    q = qty ?? min;
  const line =
    o && v
      ? {
          offerId: o.id,
          productName: p.name,
          productSlug: p.slug,
          groupKey: o.group_key,
          variantId: v.id,
          variantName: v.name,
          purchaseType: o.purchase_type,
          unitPrice: o.selling_price,
          unitShippingFee: o.shipping_fee,
          quantity: q,
          imageUrl: img?.image_url,
        }
      : null;
  const valid =
    o &&
    line &&
    Number.isInteger(q) &&
    q >= min &&
    q <= max &&
    (!o.closes_at || Date.parse(o.closes_at) > Date.now());
  const share = () => location.origin + "/shop/" + p.slug;
  return (
    <StoreContainer className="py-6">
      <Link href="/shop">← Shop</Link>
      <div className="my-5 grid gap-6 md:grid-cols-2 md:gap-10">
        <div>
          <button
            className="block w-full"
            disabled={!img}
            aria-label="Enlarge photo"
            onClick={() => dialog.current?.showModal()}
          >
            <Photo
              src={img?.image_url}
              alt={img?.alt_text || p.name}
              className="aspect-square max-h-[55vh] rounded-xl"
            />
          </button>
          <div className="mt-3 flex flex-wrap gap-2">
            {images.map((i, index) => (
              <button
                key={i.id}
                aria-pressed={img === i}
                aria-label={"Photo " + (index + 1)}
                className="rounded aria-pressed:ring-2"
                onClick={() => show(i.id)}
              >
                <Photo className="size-16" src={i.image_url} alt={i.alt_text || p.name} />
              </button>
            ))}
          </div>
          <dialog
            ref={dialog}
            className="m-auto rounded-xl p-3 backdrop:bg-black/60"
            aria-label="Product photo"
          >
            <Button onClick={() => dialog.current?.close()}>Close</Button>
            <Photo
              src={img?.image_url}
              alt={img?.alt_text || p.name}
              className="h-[75dvh] w-[85vw] [&_img]:object-contain"
            />
          </dialog>
        </div>
        <section className="min-w-0 space-y-4">
          <h1 className="text-3xl font-black md:text-4xl">{p.name}</h1>
          {o && (
            <strong className="block text-2xl text-[var(--highlight)]">
              <MoneyText value={o.selling_price} />
            </strong>
          )}
          <fieldset>
            <legend className="mb-2 font-bold">Choose an option</legend>
            <div className="flex flex-wrap gap-2">
              {p.variants.map((x) => {
                const attrs = Object.entries(x.attributes),
                  color = attrs.find(([k]) => /^colou?r$/i.test(k))?.[1];
                const labels = [x.name, ...attrs.map(([, v]) => String(v))].filter(
                  (v, i, a) => a.findIndex((t) => t.trim().toLowerCase() === v.trim().toLowerCase()) === i,
                );
                return (
                  <button
                    key={x.id}
                    className="flex items-center gap-2 rounded-lg border border-stone-300 px-3 py-2 aria-pressed:border-[var(--primary)] aria-pressed:bg-[var(--mint)]"
                    aria-pressed={x === v}
                    onClick={() => {
                      setVariant(x.id);
                      const choices = offersForVariant(p, x.id).filter((offer) =>
                        eligible(offer, Date.now()),
                      );
                      choose(choices.length === 1 ? choices[0].id : null);
                      show("");
                      setQty(null);
                      say("");
                    }}
                  >
                    {color && (
                      <span
                        aria-hidden
                        className="size-4 rounded-full border"
                        style={{ backgroundColor: color }}
                      />
                    )}
                    {labels.join(" · ")}
                  </button>
                );
              })}
            </div>
          </fieldset>
          {offers.map((a) => (
            <button
              key={a.id}
              aria-pressed={o === a}
              className="block w-full rounded-lg border border-stone-300 p-3 text-left aria-pressed:border-[var(--primary)] aria-pressed:bg-[var(--border)]"
              onClick={() => {
                choose(a.id);
                setQty(null);
                say("");
              }}
            >
              <strong>
                {offerLabel(a.purchase_type)} {a.shipping_method && " · " + a.shipping_method} ·{" "}
                <MoneyText value={a.selling_price} />
              </strong>
              {kobo(a.shipping_fee) > 0 && (
                <>
                  {" "}
                  + <MoneyText value={a.shipping_fee} /> international shipping each
                </>
              )}
              {a.closes_at && <span className="block text-sm">Order by {wat(a.closes_at)}</span>}
              {a.estimated_arrival_at && (
                <span className="block text-sm">Estimated arrival {wat(a.estimated_arrival_at)}</span>
              )}
            </button>
          ))}
          {o && line ? (
            <>
              {o.moq_min_quantity && (
                <div className="rounded-lg bg-orange-50 p-3">
                  {o.moq_qualification_mode === "pooled" ? (
                    <>
                      Together we need {o.moq_min_quantity} units.{" "}
                      {o.progress?.qualified_quantity != null && (
                        <>{o.progress.qualified_quantity} eligible units so far.</>
                      )}
                    </>
                  ) : (
                    <>
                      One eligible order must reach {o.moq_min_quantity} units. Smaller eligible orders then
                      join too. {o.progress && (o.progress.threshold_met ? "Goal reached." : "Goal pending.")}
                    </>
                  )}
                </div>
              )}
              <p className="text-sm">
                Pickup only {pickup} · Minimum {min} per order
              </p>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <Button
                    variant="outline"
                    aria-label="Decrease quantity"
                    disabled={q <= min}
                    onClick={() => setQty(q - 1)}
                  >
                    −
                  </Button>
                  <input
                    className="w-16 rounded border p-2 text-center"
                    type="number"
                    min={min}
                    max={max}
                    aria-label="Quantity"
                    value={q || ""}
                    onChange={(e) => setQty(Number(e.target.value))}
                  />
                  <Button
                    variant="outline"
                    aria-label="Increase quantity"
                    disabled={q >= max}
                    onClick={() => setQty(q + 1)}
                  >
                    +
                  </Button>
                </div>
                {valid ? (
                  <strong>
                    Estimate <MoneyText value={estimatedLineTotal(line)} />
                  </strong>
                ) : (
                  <p role="alert">
                    Check availability and enter {min}–{max} units.
                  </p>
                )}
              </div>
              <div className="grid grid-cols-2 gap-2">
                <Button
                  disabled={!valid}
                  variant="outline"
                  onClick={() => {
                    if (!eligible(o, Date.now())) {
                      say("This offer has closed.");
                      return;
                    }
                    if (q + (lines.find((l) => l.offerId === o.id)?.quantity ?? 0) > max) {
                      say("Check the quantity already in your cart.");
                      return;
                    }
                    add(line);
                    say("Added to cart.");
                  }}
                >
                  Add to cart
                </Button>
                <Button
                  disabled={!valid}
                  onClick={() => {
                    if (!eligible(o, Date.now())) {
                      say("This offer has closed.");
                      return;
                    }
                    try {
                      sessionStorage.setItem(buyKey, JSON.stringify(line));
                      router.push("/checkout?buy=1");
                    } catch {
                      say("Browser storage unavailable. Use Add to cart.");
                    }
                  }}
                >
                  Buy now
                </Button>
              </div>
            </>
          ) : (
            <p>
              {offers.length ? "Choose a purchase option above." : "This option is unavailable. Try another."}
            </p>
          )}
          <div role="status">{notice}</div>
          <p className="whitespace-pre-line">{p.description}</p>
          <div className="flex gap-5 text-sm font-bold">
            <button
              onClick={() =>
                navigator.clipboard.writeText(share()).then(
                  () => say("Link copied."),
                  () => say("Copy the address from your browser."),
                )
              }
            >
              Copy link
            </button>
            <button
              onClick={() =>
                window.open(
                  "https://wa.me/?text=" + encodeURIComponent(share()),
                  "_blank",
                  "noopener,noreferrer",
                )
              }
            >
              Share on WhatsApp
            </button>
          </div>
        </section>
      </div>
      <Remember slug={p.slug} />
      <Questions compact />
      <CustomRequest context={[p.name, v?.name].filter(Boolean).join(" · ")} />
      {!!others?.length && (
        <>
          <h2 className="my-5 text-2xl font-bold">More in {category?.name}</h2>
          <div className={grid}>
            {others.map((item) => (
              <ProductCard item={item} key={item.id} />
            ))}
          </div>
        </>
      )}
    </StoreContainer>
  );
}
