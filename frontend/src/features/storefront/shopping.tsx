"use client";
import Link from "next/link";
import { Check, ShoppingCart } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useCart, useOptionalCart } from "./cart-context";
import { useAvailability } from "./availability";
import { MoneyText, Photo, ProductPhoto, offerLabel } from "./ui";
import { imagesForVariant, type Offer, type ProductDetail, type CartLine } from "./contracts";
import { buyKey, decimal, kobo, wat } from "./journey";
export function Sheet({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!,
      previous = document.activeElement,
      overflow = document.body.style.overflow;
    dialog.showModal();
    document.body.style.overflow = "hidden";
    return () => {
      dialog.close();
      document.body.style.overflow = overflow;
      if (previous instanceof HTMLElement) previous.focus({ preventScroll: true });
    };
  }, []);
  return (
    <dialog
      className="shop-sheet"
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <div className="sticky top-0 z-10 flex items-center justify-between gap-3 bg-white p-4">
        <h2 className="break-words text-xl font-bold">{title}</h2>
        <button className="rounded border px-3 py-2" onClick={close}>
          Close
        </button>
      </div>
      {children}
    </dialog>
  );
}
export function useClock() {
  const [now, set] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => set(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return now;
}
export function eligible(o: Offer, now: number) {
  return (
    (!o.closes_at || Date.parse(o.closes_at) > now) &&
    (o.max_order_quantity ?? 10000) >= (o.min_order_quantity ?? 1)
  );
}
export function label(o: Offer) {
  return o.purchase_type === "moq"
    ? o.moq_qualification_mode === "pooled"
      ? "Pooled group buy"
      : "Single-order group buy"
    : offerLabel(o.purchase_type);
}
export function selection(p: ProductDetail, o: Offer, quantity: number): CartLine {
  const v = p.variants.find((v) => v.id === o.variant_id)!;
  return {
    offerId: o.id,
    groupKey: o.group_key,
    productSlug: p.slug,
    productName: p.name,
    variantId: v.id,
    variantName: v.name,
    purchaseType: o.purchase_type,
    unitPrice: o.selling_price,
    unitShippingFee: o.shipping_fee,
    quantity,
    imageUrl: imagesForVariant(p, v.id)[0]?.image_url,
  };
}
function total(line: CartLine) {
  return (kobo(line.unitPrice) + kobo(line.unitShippingFee)) * line.quantity;
}
export function minimum(total: number, percentage: string) {
  return Number((BigInt(total) * BigInt(kobo(percentage)) + BigInt(9999)) / BigInt(10000));
}
function Quantity({
  value,
  min,
  max,
  change,
}: {
  value: number;
  min: number;
  max: number;
  change: (n: number) => void;
}) {
  return (
    <div className="inline-flex items-center rounded-lg border">
      <button
        className="size-10"
        aria-label="Decrease quantity"
        disabled={value <= min}
        onClick={() => change(value - 1)}
      >
        −
      </button>
      <input
        type="number"
        min={min}
        max={max}
        aria-label="Quantity"
        className="w-16 text-center"
        value={value || ""}
        onChange={(e) => change(Number(e.target.value))}
      />
      <button
        className="size-10"
        aria-label="Increase quantity"
        disabled={value >= max}
        onClick={() => change(value + 1)}
      >
        +
      </button>
    </div>
  );
}
export function Add({ p, offers }: { p: ProductDetail; offers: Offer[] }) {
  const cart = useOptionalCart(),
    [open, show] = useState(false),
    [message, say] = useState("");
  const added = message === "Added to cart.";
  useEffect(() => {
    if (!added) return;
    const timer = setTimeout(() => say(""), 1600);
    return () => clearTimeout(timer);
  }, [added]);
  const first = offers[0],
    v = p.variants?.[0];
  function add(o: Offer, n: number) {
    if (!cart?.ready || !eligible(o, Date.now())) return "Availability changed. Choose an open option.";
    const old = cart.lines.find((l) => l.offerId === o.id);
    if (
      old &&
      (old.variantId !== o.variant_id ||
        (old.groupKey && old.groupKey !== o.group_key) ||
        kobo(old.unitPrice) !== kobo(o.selling_price) ||
        kobo(old.unitShippingFee) !== kobo(o.shipping_fee))
    )
      return "Terms changed. Remove the old item in your cart first.";
    if ((old?.quantity ?? 0) + n > (o.max_order_quantity ?? 10000))
      return "Check the quantity already in your cart.";
    cart.add(selection(p, o, n));
    say("Added to cart.");
    show(false);
    return "";
  }
  return (
    <>
      <button
        type="button"
        className="absolute right-1.5 top-1.5 z-20 grid size-11 place-items-center rounded-full border border-white/70 bg-[var(--primary)] text-white shadow-md transition-colors hover:bg-[var(--hover)] active:bg-[var(--pressed)] sm:right-2 sm:top-2"
        title="Add to cart"
        disabled={!cart?.ready || !first}
        aria-label={"Add to cart · " + p.name}
        onClick={() => {
          say("");
          if (
            p.variants.length === 1 &&
            v.name === "Default" &&
            !Object.keys(v.attributes ?? {}).length &&
            first.variant_id === v.id &&
            p.offers.filter((o) => eligible(o, Date.now())).length === 1 &&
            first.purchase_type === "in_stock" &&
            first.min_order_quantity === 1
          ) {
            const error = add(first, 1);
            if (error) say(error);
          } else show(true);
        }}
      >
        {added ? <Check size={21} aria-hidden /> : <ShoppingCart size={20} aria-hidden />}
      </button>
      {message && (
        <p role="status" className={added ? "sr-only" : "px-2 pt-2 text-xs text-[var(--error)]"}>
          {message}
        </p>
      )}
      {open && <Quick p={p} offers={offers} close={() => show(false)} add={add} />}
    </>
  );
}
function OptionPrice({ offer }: { offer: Offer }) {
  return (
    <span className="block text-sm">
      <strong><MoneyText value={offer.selling_price} /></strong> each
      {offer.min_order_quantity > 1 && <> · Min {offer.min_order_quantity}</>}
      {kobo(offer.shipping_fee) > 0 && <> + <MoneyText value={offer.shipping_fee} /> shipping per item</>}
      {offer.batch_name && <> · {offer.batch_name}</>}
      {offer.shipping_method && <> · {offer.shipping_method}</>}
    </span>
  );
}

function Quick({
  p,
  offers,
  close,
  add,
}: {
  p: ProductDetail;
  offers: Offer[];
  close: () => void;
  add: (o: Offer, n: number) => string;
}) {
  const router = useRouter(),
    now = useClock(),
    [variant, select] = useState(""),
    [id, pick] = useState(""),
    [q, set] = useState(1),
    [message, say] = useState(""),
    [search, filter] = useState(""),
    [busy, lock] = useState(false);
  const [savedTerms, remember] = useState("");
  const fingerprint = (o: Offer) =>
    JSON.stringify([
      o.variant_id,
      o.id,
      o.group_key,
      o.selling_price,
      o.shipping_fee,
      o.min_order_quantity,
      o.max_order_quantity,
      o.closes_at,
      o.deposit_percentage,
    ]);
  function choose(offer: Offer) {
    if (offer.id !== id || savedTerms !== fingerprint(offer)) {
      set(offer.min_order_quantity);
    }
    remember(fingerprint(offer));
    pick(offer.id);
    say("");
  }
  const options = offers.filter((o) => eligible(o, now)),
    o = options.find((o) => o.id === id && o.variant_id === variant),
    line = o ? selection(p, o, q) : null;
  const valid =
    !!o &&
    fingerprint(o) === savedTerms &&
    Number.isInteger(q) &&
    q >= o.min_order_quantity &&
    q <= (o.max_order_quantity ?? 10000);
  const estimate = line && valid ? total(line) : 0,
    due = o?.deposit_percentage ? minimum(estimate, o.deposit_percentage) : null;
  return (
    <Sheet title={p.name} close={close}>
      <div className="space-y-3 px-5 pb-4">
        <ProductPhoto
          name={p.name}
          images={p.images}
          variantId={variant || undefined}
          className="shop-fit h-44 rounded-xl"
        />
        {p.variants.length > 8 && (
          <input
            aria-label="Filter variants"
            placeholder="Find a colour or size"
            className="w-full rounded border p-2"
            value={search}
            onChange={(e) => {
              filter(e.target.value);
              select("");
              pick("");
            }}
          />
        )}
        <p className="font-semibold">Choose a variant</p>
        {p.variants
          .filter((v) => v.name.toLowerCase().includes(search.toLowerCase()))
          .map((v) => {
            const choices = options.filter((o) => o.variant_id === v.id);
            return (
              <div key={v.id}>
                <button
                  disabled={!choices.length}
                  className="flex w-full items-center gap-3 rounded-lg border p-2 text-left aria-pressed:border-[var(--primary)] aria-pressed:bg-[var(--mint)] disabled:opacity-60"
                  aria-pressed={variant === v.id}
                  onClick={() => {
                    select(v.id);
                    if (choices.length === 1) choose(choices[0]);
                    else if (variant !== v.id) {
                      pick("");
                      say("");
                    }
                  }}
                >
                  <ProductPhoto
                    name=""
                    images={p.images}
                    variantId={v.id}
                    className="size-14 shrink-0 rounded"
                  />
                  <span className="min-w-0 break-words">
                    <strong>{v.name}</strong>{" "}
                    {Object.values(v.attributes ?? {})
                      .filter((attr) => !v.name.toLowerCase().includes(String(attr).toLowerCase()))
                      .join(" · ")}
                    {choices.length === 1 ? (
                      <>
                        <span className="block text-xs">{label(choices[0])}</span>
                        <OptionPrice offer={choices[0]} />
                      </>
                    ) : (
                      <span className="block text-sm">
                        {choices.length ? choices.length + " purchase options" : "Unavailable"}
                      </span>
                    )}
                  </span>
                  {variant === v.id && <Check className="ml-auto shrink-0" size={20} aria-hidden />}
                </button>
                {variant === v.id && choices.length > 1 && (
                  <fieldset className="mt-2 space-y-2 pl-3">
                    <legend className="text-sm font-semibold">Choose a purchase option</legend>
                    {choices.map((c) => (
                      <button
                        key={c.id}
                        aria-pressed={c.id === id}
                        className="flex w-full items-center gap-2 rounded-lg border p-3 text-left aria-pressed:border-[var(--primary)] aria-pressed:bg-[var(--mint)]"
                        onClick={() => choose(c)}
                      >
                        <span className="min-w-0 break-words">
                          {label(c)}
                          <OptionPrice offer={c} />
                          {c.estimated_arrival_at&&<span className="block text-xs">Expected {wat(c.estimated_arrival_at)}</span>}
                          {c.closes_at && <span className="block text-xs">Order by {wat(c.closes_at)}</span>}
                        </span>
                        <span className="ml-auto shrink-0 text-sm font-semibold">
                          {c.id === id ? "Selected" : "Select"}
                        </span>
                      </button>
                    ))}
                  </fieldset>
                )}
              </div>
            );
          })}
        {o && fingerprint(o) !== savedTerms && (
          <p role="alert">Offer terms changed. Select this option again to accept the new terms.</p>
        )}
        {id && !o && <p role="alert">This option closed. Choose another available option.</p>}
        {o && fingerprint(o) === savedTerms && (
          <>
            <p>
              Minimum per order {o.min_order_quantity} · Maximum {o.max_order_quantity ?? 10000}
            </p>
            {o.moq_min_quantity && (
              <p>
                {o.moq_qualification_mode === "pooled"
                  ? String(o.progress?.qualified_quantity ?? 0) + " eligible units of " + o.moq_min_quantity
                  : "One eligible order must reach " +
                    o.moq_min_quantity +
                    " units. Smaller orders participate once qualified."}{" "}
                {o.progress?.threshold_met ? "Target met" : "Target pending"}
              </p>
            )}
            {o.closes_at && <p>Order by {wat(o.closes_at)}</p>}
            {o.estimated_arrival_at && <p>Estimated arrival {wat(o.estimated_arrival_at)}</p>}
            <Quantity value={q} min={o.min_order_quantity} max={o.max_order_quantity ?? 10000} change={set} />
            {valid ? (
              <div className="rounded-xl bg-[var(--mint)] p-3" aria-live="polite">
                <p>
                  Subtotal <MoneyText value={decimal(kobo(o.selling_price) * q)} />
                  {kobo(o.shipping_fee) > 0 && (
                    <>
                      {" "}
                      · Shipping <MoneyText value={decimal(kobo(o.shipping_fee) * q)} />
                    </>
                  )}
                </p>
                <strong>
                  Estimated total <MoneyText value={decimal(estimate)} />
                </strong>
                {due !== null && (
                  <p>
                    Due now <MoneyText value={decimal(due)} /> · Later{" "}
                    <MoneyText value={decimal(estimate - due)} />
                  </p>
                )}
              </div>
            ) : (
              <p role="alert">Choose a whole quantity within the limits.</p>
            )}
          </>
        )}
      </div>
      <div className="sticky bottom-0 grid grid-cols-2 gap-2 bg-white p-4">
        {valid && line && (
          <p className="col-span-2 flex gap-2 text-sm" role="status">
            <span className="min-w-0 truncate">{line.variantName}</span>
            <strong className="ml-auto shrink-0">× {q} · <MoneyText value={decimal(estimate)} /></strong>
          </p>
        )}
        {message && (
          <p className="col-span-2" role="alert">
            {message}
          </p>
        )}
        <button
          className="shop-primary"
          disabled={!valid || busy}
          onClick={() => {
            if (o) say(add(o, q));
          }}
        >
          Add to cart
        </button>
        <button
          className="shop-checkout"
          disabled={!valid || busy}
          onClick={() => {
            if (!o || !line || !eligible(o, Date.now())) return;
            try {
              sessionStorage.setItem(buyKey, JSON.stringify(line));
              lock(true);
              router.push("/checkout?buy=1");
            } catch {
              say("Browser storage is unavailable. Use Add to cart.");
            }
          }}
        >
          Buy now
        </button>
        <Link
          className="col-span-2 text-center underline"
          href={"/shop/" + encodeURIComponent(p.slug) + (o ? "?offer=" + encodeURIComponent(o.id) : "")}
        >
          View full details
        </Link>
      </div>
    </Sheet>
  );
}
export function ShoppingArea({ children, active }: { children: ReactNode; active: boolean }) {
  const { lines, ready } = useCart(),
    [collapsed, collapse] = useState(false),
    [sheet, show] = useState(false);
  const visible = active && ready && lines.length > 0;
  useEffect(() => {
    if (!visible) show(false);
    if (!lines.length) collapse(false);
  }, [visible, lines.length]);
  return (
    <div className={visible ? "shop-layout" + (collapsed ? " folded" : "") : ""}>
      <main className="min-w-0">{children}</main>
      {visible && <CartPanel collapsed={collapsed} collapse={collapse} sheet={sheet} show={show} />}
    </div>
  );
}
function CartPanel({
  collapsed,
  collapse,
  sheet,
  show,
}: {
  collapsed: boolean;
  collapse: (v: boolean) => void;
  sheet: boolean;
  show: (v: boolean) => void;
}) {
  const { lines, update, remove } = useCart();
  const toggle = useRef<HTMLButtonElement>(null);
  useClock();
  const { checking, eligible, blocked, offers } = useAvailability(lines);
  const groups = new Map<string, CartLine[]>();
  for (const l of eligible) {
    const key = offers.get(l.offerId)?.group_key;
    if (key) groups.set(key, [...(groups.get(key) ?? []), l]);
  }
  const count = lines.reduce((sum, l) => sum + l.quantity, 0),
    sum = eligible.reduce((sum, l) => sum + total(l), 0);
  const due = [...groups.values()].reduce(
    (sum, items) => {
      const percent = offers.get(items[0].offerId)?.deposit_percentage;
      return percent && sum !== null
        ? sum +
            minimum(
              items.reduce((n, l) => n + total(l), 0),
              percent,
            )
        : null;
    },
    0 as number | null,
  );
  const panel = (
    <div className="shop-panel">
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {lines.map((l) => {
          const o = offers.get(l.offerId),
            error = blocked.get(l.offerId);
          return (
            <div className="mb-3 space-y-2 border-b pb-3 text-sm" key={l.offerId}>
              <div className="flex gap-3">
                <Photo src={l.imageUrl} alt="" className="size-14 shrink-0 rounded" />
                <Link
                  className="min-w-0 break-words font-bold"
                  href={"/shop/" + encodeURIComponent(l.productSlug)}
                  onClick={() => show(false)}
                >
                  {l.productName}
                  {l.variantName !== "Default" && " · " + l.variantName}
                </Link>
              </div>
              <p>
                {o ? label(o) : offerLabel(l.purchaseType)} · <MoneyText value={l.unitPrice} /> each{" "}
                {kobo(l.unitShippingFee) > 0 && (
                  <>
                    + <MoneyText value={l.unitShippingFee} /> shipping each
                  </>
                )}
              </p>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Quantity
                  value={l.quantity}
                  min={o?.min_order_quantity ?? 1}
                  max={o?.max_order_quantity ?? 10000}
                  change={(n) => update(l.offerId, n)}
                />
                <button className="underline" onClick={() => remove(l.offerId)}>
                  Remove
                </button>
              </div>
              <strong>
                <MoneyText value={decimal(total(l))} />
              </strong>
              {error && (
                <p role="alert" className="text-red-800">
                  {error}
                </p>
              )}
            </div>
          );
        })}
      </div>
      <div className="space-y-2 border-t p-4 text-sm">
        {checking ? (
          <p role="status">Checking availability…</p>
        ) : (
          <>
            {[...groups].map(([key, items]) => {
              const offer = offers.get(items[0].offerId)!,
                amount = items.reduce((sum, l) => sum + total(l), 0);
              return (
                <p key={key}>
                  {label(offer)} {offer.batch_name} {offer.shipping_method} · <MoneyText value={decimal(amount)} />
                  {offer.deposit_percentage && (
                    <>
                      {" "}
                      · Due now <MoneyText value={decimal(minimum(amount, offer.deposit_percentage))} />
                    </>
                  )}
                </p>
              );
            })}
            {groups.size > 1 && due !== null && (
              <p>
                Minimum due now <MoneyText value={decimal(due)} />
              </p>
            )}
            {groups.size > 1 && <p>{groups.size} orders · One payment available</p>}
            <p className="text-base font-bold">
              Estimated total <MoneyText value={decimal(sum)} />
            </p>
          </>
        )}
        {!checking && eligible.length ? (
          <Link onClick={() => show(false)} className="shop-checkout block text-center" href="/checkout">
            Proceed to checkout
          </Link>
        ) : !checking ? (
          <p>Correct or remove unavailable items to proceed.</p>
        ) : null}
        <div className="flex flex-wrap justify-between gap-1 underline">
          <Link href="/cart" onClick={() => show(false)}>
            View full cart
          </Link>
          <button
            onClick={() => {
              if (sheet) show(false);
              else {
                collapse(true);
                toggle.current?.focus();
              }
            }}
          >
            Continue shopping
          </button>
        </div>
      </div>
    </div>
  );
  return (
    <>
      <aside className="shop-rail">
        <button
          ref={toggle}
          className="w-full p-3 text-left font-bold"
          onClick={() => collapse(!collapsed)}
          aria-expanded={!collapsed}
        >
          {collapsed ? "Open cart" : "Your cart"} ({count}) {collapsed ? "＋" : "−"}
        </button>
        {!collapsed && panel}
      </aside>
      <button className="shop-bar" onClick={() => show(true)}>
        {count} items ·{" "}
        {checking ? (
          "Checking…"
        ) : (
          <>
            Est. <MoneyText value={decimal(sum)} />
          </>
        )}{" "}
        · View cart
      </button>
      {sheet && (
        <Sheet title="Your cart" close={() => show(false)}>
          {panel}
        </Sheet>
      )}
    </>
  );
}
