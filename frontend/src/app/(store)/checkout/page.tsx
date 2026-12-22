"use client";
import { Breakdown, paymentPlan, type Choice } from "@/features/storefront/payment-plan";
import { useStoreConfig } from "@/features/storefront/store-config";
import { useMemo, useState, useRef, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api/client";
import { useCart } from "@/features/storefront/cart-context";
import { useAvailability } from "@/features/storefront/availability";
import {
  cartQuoteItems,
  checkoutKey,
  quoteExpired,
  type CartLine,
  type CreatedOrders,
  type QuoteGroup,
} from "@/features/storefront/contracts";
import { publicError, quoteCart, requiresRequote } from "@/features/storefront/api";
import { MoneyText, Photo, StoreContainer, StoreError, offerLabel } from "@/features/storefront/ui";
import {
  buyKey,
  retryKey,
  wat,
  pickup,
  disclosure,
  kobo,
  decimal,
  pay,
  guest,
} from "@/features/storefront/journey";

export default function Checkout() {
  const policies = useStoreConfig(),
    docs = policies.data?.documents;
  const cart = useCart(),
    router = useRouter();
  const [token, setToken] = useState("");
  const [transfer, setTransfer] = useState<CartLine[] | null>(null);
  async function importCart() {
    lock(true);
    fail("");
    try {
      await guest("session");
      setTransfer(await guest<CartLine[]>("whatsapp", { token }));
      start(true);
    } catch {
      fail("This link is expired, unavailable or open on another device. Type Cart in WhatsApp for a new link.");
    } finally {
      lock(false);
    }
  }
  const [buy, setBuy] = useState<CartLine | null>(null),
    [ready, start] = useState(false),
    [error, fail] = useState(""),
    [created, placed] = useState(false),
    [busy, lock] = useState(false);
  const [combined, combine] = useState<Choice>({});
  const [selected, select] = useState<Record<string, boolean>>({}),
    [choices, choose] = useState<Record<string, string>>({}),
    [changed, warn] = useState(false),
    [wait, setWait] = useState(0);
  const previous = useRef(""),
    attempt = useRef<{ key: string; fingerprint: string } | null>(null),
    locked = useRef(false);
  const remove = useRef(cart.removeMany);
  useEffect(() => {
    let stopped = false;
    async function restore() {
      const direct = new URLSearchParams(location.search).has("buy");
      const key = sessionStorage.getItem(retryKey);
      if (key) {
        const recovery = await guest<{ created: boolean; offers: string[] }>("recover", { key });
        if (stopped) return;
        sessionStorage.removeItem(retryKey);
        if (recovery.created) {
          if (sessionStorage.getItem(retryKey + "-mode") === "buy") sessionStorage.removeItem(buyKey);
          else if (sessionStorage.getItem(retryKey + "-mode") !== "wa") remove.current(recovery.offers);
          placed(true);
          router.replace("/my-orders");
          return;
        }
      }
      const link = new URLSearchParams(location.hash.slice(1)).get("wa");
      if (link) {
        setToken(link);
        return;
      }
      if (direct) {
        const line = JSON.parse(sessionStorage.getItem(buyKey) ?? "null");
        if (!line) {
          router.replace("/my-orders");
          return;
        }
        setBuy(line);
      }
      start(true);
    }
    if (cart.ready)
      void restore().catch(() =>
        fail("We couldn’t check your last order. Check My Orders or track it before placing another."),
      );
    return () => {
      stopped = true;
    };
  }, [cart.ready, router]);
  const lines = useMemo(() => transfer ?? (buy ? [buy] : cart.lines), [transfer, buy, cart.lines]);
  const { checking, eligible, blocked, offers } = useAvailability(lines);
  const items = cartQuoteItems(eligible);
  const quote = useQuery({
    queryKey: ["checkout", items],
    enabled: ready && !checking && !!items.length && !created && !busy,
    queryFn: () => quoteCart(items),
    retry: false,
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const { data, refetch } = quote;
  useEffect(() => {
    if (!data || created || busy || quote.isError || quote.isFetching) return;
    const current = JSON.stringify(data.groups);
    if (
      (previous.current && current !== previous.current) ||
      (!previous.current &&
        data.groups.some((g) =>
          g.items.some((i) => {
            const prior = lines.find((line) => line.offerId === i.offer_id);
            return (
              prior &&
              (kobo(i.unit_price) !== kobo(prior.unitPrice) ||
                kobo(i.unit_shipping_fee) !== kobo(prior.unitShippingFee))
            );
          }),
        ))
    ) {
      warn(true);
      choose({});
      combine({});
    }
    previous.current = current;
    const timer = setTimeout(
      () => void refetch(),
      Math.max(
        1000,
        Math.min(
          Date.parse(data.expires_at),
          ...data.groups.flatMap((g) => (g.closes_at ? [Date.parse(g.closes_at)] : [])),
        ) -
          Date.now() +
          250,
      ),
    );
    return () => clearTimeout(timer);
  }, [data, created, busy, refetch, quote.isError, quote.isFetching, lines]);
  useEffect(() => {
    if (!quote.error) setWait(0);
    if (quote.error instanceof ApiError && quote.error.status === 429) setWait(quote.error.retryAfter ?? 60);
  }, [quote.error, quote.errorUpdatedAt]);
  useEffect(() => {
    if (wait) {
      const t = setTimeout(() => setWait(wait - 1), 1000);
      return () => clearTimeout(t);
    }
  }, [wait]);
  const groups = data?.groups ?? [],
    chosen = groups.filter((g) => groups.length === 1 || selected[g.key] !== false);
  const parts = chosen.map((g, i) => ({
    key: g.key,
    name:
      i +
      1 +
      ". " +
      offerLabel(g.purchase_type) +
      (g.batch_name ? " · " + g.batch_name : "") +
      " · " +
      g.items.map((it) => it.product_name + " " + it.variant_name + " × " + it.quantity).join(", "),
    minimum: kobo(g.required_initial_payment),
    maximum: kobo(g.total_amount),
  }));
  const plan = paymentPlan(parts, combined);
  const amount = (g: QuoteGroup) =>
    chosen.length > 1 ? plan.shares[g.key] : (choices[g.key] ?? g.required_initial_payment);
  const now = chosen.reduce((sum, g) => sum + kobo(amount(g)), 0);
  const valid =
    chosen.length > 0 &&
    (chosen.length === 1 || plan.valid) &&
    chosen.every(
      (g) => kobo(amount(g)) >= kobo(g.required_initial_payment) && kobo(amount(g)) <= kobo(g.total_amount),
    );
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (locked.current || !data || !valid || quote.isFetching || quote.isError) return;
    if (quoteExpired(data.expires_at) || chosen.some((g) => g.closes_at && quoteExpired(g.closes_at))) {
      warn(true);
      void refetch();
      return;
    }
    const form = new FormData(e.currentTarget);
    if (!form.has("agreement") || !docs || !policies.data?.checkout_enabled || policies.isError) {
      fail("Please review the current terms and refunds before ordering.");
      return;
    }
    const phone = String(form.get("phone"))
      .replace(/[\s().-]/g, "")
      .replace(/^0/, "+234")
      .replace(/^234/, "+234");
    if (!/^\+[1-9]\d{7,14}$/.test(phone)) {
      fail("Enter a valid phone number with country code or a Nigerian mobile number.");
      return;
    }
    const payload = {
      customer: {
        full_name: String(form.get("name")).trim(),
        email: String(form.get("email")).trim(),
        phone_number: phone,
        ...(token && form.has("updates") ? { whatsapp_consent: true } : {}),
      },
      acceptance: { agreed: true, terms: docs.terms.version, refunds: docs.refunds.version },
      customer_note: form.get("note") || null,
      quote_token: data.quote_token,
      selected_groups: chosen.map((g) => g.key),
    };
    locked.current = true;
    lock(true);
    fail("");
    let done = false;
    try {
      const prior = sessionStorage.getItem(retryKey);
      if (prior) {
        const result = await guest<{ created: boolean; offers: string[] }>("recover", { key: prior });
        if (result.created) {
          if (!buy && !token) cart.removeMany(result.offers);
          else if (buy) sessionStorage.removeItem(buyKey);
          sessionStorage.removeItem(retryKey);
          placed(true);
          router.replace("/my-orders");
          return;
        }
      }
      await guest("session");
      attempt.current = checkoutKey(attempt.current, payload, () => crypto.randomUUID());
      const key = attempt.current.key;
      sessionStorage.setItem(retryKey, key);
      sessionStorage.setItem(retryKey + "-mode", token ? "wa" : buy ? "buy" : "cart");
      const order = { ...payload, idempotency_key: key };
      const result = token
        ? await guest<CreatedOrders>("whatsapp/checkout", { payload: order, transfer: { token } })
        : await guest<CreatedOrders>("checkout", order);
      done = true;
      placed(true);
      if (buy) sessionStorage.removeItem(buyKey);
      else if (!token) cart.removeMany(chosen.flatMap((g) => g.items.map((i) => i.offer_id)));
      sessionStorage.removeItem(retryKey);
      if (result.orders.length === 1)
        await pay({ order_reference: result.orders[0].reference }, decimal(now), crypto.randomUUID());
      else {
        const allocations = result.orders.map((o) => {
          if (!o.group_key || !plan.shares[o.group_key]) throw new Error("Unable to match order");
          return { order_reference: o.reference, amount: plan.shares[o.group_key] };
        });
        await pay(
          { order_reference: allocations[0].order_reference },
          decimal(now),
          crypto.randomUUID(),
          allocations,
        );
      }
    } catch (err) {
      if (done) {
        fail("Your order was placed. Check My Orders to resume payment.");
        return;
      }
      if (err instanceof ApiError && err.status < 500) sessionStorage.removeItem(retryKey);
      if (requiresRequote(err)) {
        void policies.refetch();
        warn(true);
        void refetch();
      }
      fail(publicError(err));
    } finally {
      lock(false);
      locked.current = false;
    }
  }
  if (token && !transfer) return (
    <StoreContainer className="space-y-4 py-10">
      <h1 className="text-3xl font-bold">Your WhatsApp cart</h1>
      <p>Open this cart on this device to review current prices. Your website cart stays separate.</p>
      {error && <p role="alert">{error}</p>}
      <Button disabled={busy} onClick={importCart}>Review cart</Button>
    </StoreContainer>
  );
  if (created || (!ready && error) || (ready && !lines.length))
    return (
      <StoreContainer className="space-y-4 py-10">
        <h1 className="text-3xl font-bold">
          {created ? "Order placed" : error ? "Check your order" : "No items to check out"}
        </h1>
        <p role="status">{error || (created ? "Payment still needs confirmation." : "")}</p>
        <Button asChild>
          <Link href="/my-orders">My Orders</Link>
        </Button>{" "}
        <Link href="/shop">Continue shopping</Link>
      </StoreContainer>
    );
  return (
    <StoreContainer className="py-7">
      <h1 className="mb-6 text-3xl font-black">Checkout</h1>
      <form onSubmit={submit} className="grid items-start gap-6 lg:grid-cols-[1fr_1.15fr]">
        <fieldset disabled={busy} className="min-w-0 space-y-4">
          <legend className="text-xl font-bold">Your details</legend>
          <label className="block">
            Full name
            <Input
              name="name"
              autoComplete="name"
              required
              minLength={2}
              maxLength={150}
              pattern=".*\S.*\S.*"
            />
          </label>
          <label className="block">
            Phone number
            <Input
              name="phone"
              type="tel"
              autoComplete="tel"
              placeholder="0801 234 5678"
              required
              minLength={8}
              maxLength={32}
            />
          </label>
          <label className="block">
            Email
            <Input
              name="email"
              type="email"
              autoComplete="email"
              required
              maxLength={254}
              pattern=".+@.+\..+"
            />
          </label>
          <label className="block">
            Order note (optional)
            <textarea
              name="note"
              maxLength={2000}
              className="mt-1 block w-full rounded-lg border border-stone-300 bg-white p-3"
            />
          </label>
          <p className="text-sm">
            WhatsApp updates are automatic for subscribed numbers. Send STOP to opt out.{" "}
            <Link className="underline" href="/privacy" target="_blank">
              Privacy Policy
            </Link>
          </p>
          <p className="text-sm">
            Orders stay available to this browser for up to 24 hours. On a shared device, use Forget in My
            Orders when finished.
          </p>
        </fieldset>
        <section className="min-w-0 space-y-4 rounded-xl border border-stone-200 bg-white p-4 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-black">Order summary</h2>
            <span className="rounded-full bg-[var(--mint)] px-3 py-1 text-sm font-semibold">Pickup only</span>
          </div>
          {pickup && <p className="text-sm">{pickup}</p>}
          {!!blocked.size && (
            <Link className="block text-red-800 underline" href="/cart">
              Some items are unavailable and have been excluded. Review cart.
            </Link>
          )}
          {(!ready || checking || quote.isFetching) && <p role="status">Confirming stock and prices…</p>}
          {quote.isError && (
            <StoreError
              message={wait ? "Please retry in " + wait + " seconds." : publicError(quote.error)}
              retry={wait ? undefined : () => void refetch()}
            />
          )}
          {changed && (
            <p role="alert" className="bg-amber-100 p-3">
              Your terms have been refreshed. Check prices, quantities, payment choices and dates again before
              confirming.
            </p>
          )}
          {groups.length > 1 && (
            <p>
              Select the orders to pay for together. Stock must be paid in full. Each preorder or group buy
              needs at least its deposit.
            </p>
          )}
          {groups.map((g) => (
            <div key={g.key} className="space-y-3 border-t border-stone-200 pt-4 text-sm">
              <label className="font-bold">
                {groups.length > 1 && (
                  <input
                    type="checkbox"
                    disabled={busy}
                    checked={chosen.includes(g)}
                    onChange={(e) => {
                      combine({});
                      select({ ...selected, [g.key]: e.target.checked });
                    }}
                  />
                )}{" "}
                {offerLabel(g.purchase_type)} {g.batch_name} {g.shipping_method}
              </label>
              {g.items.map((i) => (
                <div className="flex items-center gap-3" key={i.offer_id}>
                  <Photo
                    src={lines.find((l) => l.offerId === i.offer_id)?.imageUrl}
                    alt={i.product_name}
                    className="size-14 shrink-0 rounded"
                  />
                  <span>
                    {i.product_name} · {i.variant_name} × {i.quantity}
                  </span>
                  <span className="ml-auto shrink-0 font-semibold">
                    <MoneyText value={i.unit_price} /> each
                  </span>
                </div>
              ))}
              {g.purchase_type === "moq" &&
                g.items.slice(0, 1).map((item) => {
                  const offer = offers?.get(item.offer_id);
                  return (
                    <p key={item.offer_id}>
                      {offer?.moq_qualification_mode === "pooled"
                        ? "Eligible orders combine toward the target."
                        : "One eligible order must reach the target. Smaller orders participate once qualified."}{" "}
                      Target {offer?.moq_min_quantity} units.
                    </p>
                  );
                })}
              {g.closes_at && <p>Order by {wat(g.closes_at)}</p>}
              {g.estimated_arrival_at && <p>Estimated arrival {wat(g.estimated_arrival_at)}</p>}
              <dl className="space-y-2 rounded-lg bg-stone-50 p-3 tabular-nums">
                {(
                  [
                    ["Subtotal", g.subtotal],
                    ["International shipping", g.shipping_total],
                    ["Order total", g.total_amount],
                  ] as const
                ).map(([name, n], i) => (
                  <div
                    key={name}
                    className={
                      "flex justify-between gap-2 " + (i === 2 ? "border-t pt-2 text-base font-bold" : "")
                    }
                  >
                    <dt>{name}</dt>
                    <dd>
                      <MoneyText value={n} />
                    </dd>
                  </div>
                ))}
              </dl>
              {chosen.length > 1 || !chosen.includes(g) ? null : g.total_amount !==
                g.required_initial_payment ? (
                <>
                  <fieldset disabled={!chosen.includes(g) || busy} className="grid grid-cols-2 gap-2">
                    <legend className="mb-2 font-semibold">Choose how much to pay</legend>
                    {[g.required_initial_payment, g.total_amount].map((v, i) => (
                      <Button
                        type="button"
                        variant="outline"
                        key={v}
                        aria-pressed={kobo(amount(g)) === kobo(v)}
                        className="h-auto flex-wrap whitespace-normal py-3 aria-pressed:border-teal-800 aria-pressed:bg-teal-50"
                        onClick={() => choose({ ...choices, [g.key]: v })}
                      >
                        {i ? "Full" : "Deposit"} <MoneyText value={v} />
                      </Button>
                    ))}
                    <label className="col-span-2 grid items-center gap-2 sm:grid-cols-2">
                      Pay now (₦)
                      <Input
                        type="number"
                        step="0.01"
                        min={g.required_initial_payment}
                        max={g.total_amount}
                        required
                        value={amount(g)}
                        onChange={(e) => choose({ ...choices, [g.key]: e.target.value })}
                      />
                    </label>
                  </fieldset>
                  {valid && chosen.includes(g) && (
                    <p className="flex justify-between gap-2 font-medium">
                      Due later <MoneyText value={decimal(kobo(g.total_amount) - kobo(amount(g)))} />
                    </p>
                  )}
                </>
              ) : (
                <strong>
                  Due now <MoneyText value={g.total_amount} />
                </strong>
              )}
            </div>
          ))}
          {chosen.length > 1 && (
            <Breakdown parts={parts} choice={combined} change={combine} disabled={busy} />
          )}
          {!chosen.length && <p role="alert">Select at least one order.</p>}
          {data && (
            <p className="text-sm">
              Pay by {wat(data.expires_at)} or the order deadline above, whichever comes first.
            </p>
          )}
          <p className="text-sm text-stone-700">{disclosure}</p>
          {policies.isError ? (
            <StoreError message="Unable to load policies." retry={() => void policies.refetch()} />
          ) : policies.data && !policies.data.checkout_enabled ? (
            <p role="alert">We’ve paused checkout until our policies take effect.</p>
          ) : docs && !docs.terms.published ? (
            <p className="text-xs text-stone-600">These policies aren’t in effect yet.</p>
          ) : null}
          {token && (
            <label className="block">
              <input type="checkbox" name="updates" /> Send me order updates and payment receipts on WhatsApp.
              If you already have a profile, send us START SPH UPDATES on WhatsApp. Send STOP to opt out.
            </label>
          )}
          <label
            className="block"
            key={JSON.stringify([
              docs?.terms.version,
              docs?.refunds.version,
              data?.quote_token,
              chosen.map((g) => [g.key, amount(g)]),
            ])}
          >
            <input required name="agreement" type="checkbox" /> I agree to the{" "}
            <Link target="_blank" className="underline" href="/terms">
              Terms and Conditions
            </Link>{" "}
            and{" "}
            <Link target="_blank" className="underline" href="/refunds">
              Refund Policy
            </Link>
          </label>
          {error && (
            <p role="alert" className="text-red-800">
              {error}
            </p>
          )}
          <Button
            type="submit"
            className="w-full"
            disabled={
              !policies.data?.checkout_enabled ||
              policies.isError ||
              !ready ||
              checking ||
              busy ||
              !valid ||
              quote.isFetching ||
              quote.isError
            }
          >
            {busy
              ? "Placing order…"
              : chosen.length > 1
                ? "Pay for " + chosen.length + " orders together"
                : changed
                  ? "Confirm changes and proceed to payment"
                  : "Proceed to payment"}
          </Button>
          <Link className="block text-center underline" href="/cart">
            Review cart
          </Link>
        </section>
      </form>
    </StoreContainer>
  );
}
