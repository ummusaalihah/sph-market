"use client";
import Link from "next/link";
import { useState, useEffect } from "react";
import { useQueries } from "@tanstack/react-query";
import { pickup } from "./journey";
import { usePublicQuery, publicRequest } from "./api";
import { Photo, ProductCard, StoreContainer, StoreError, StoreLoading, grid } from "./ui";
import type { Category, ProductDetail } from "./contracts";
import { useStoreConfig, botUrl, requestUrl, type Policy, type StoreConfig } from "./store-config";
function SupportLinks({ config }: { config?: StoreConfig }) {
  const bot = botUrl(config);
  return (
    <>
      {bot && (
        <a className="block underline" href={bot} target="_blank" rel="noopener noreferrer">
          Message us on WhatsApp
        </a>
      )}
      {config?.support_email && (
        <a className="block break-all underline" href={"mailto:" + config.support_email}>
          {config.support_email}
        </a>
      )}
    </>
  );
}

export function CustomRequest({ context = "" }: { context?: string }) {
  const config = useStoreConfig();
  const url = requestUrl(config.data, context);
  return (
    <section id="custom" className="my-6 rounded-xl bg-[var(--peach)] p-5">
      <h2 className="text-xl font-bold">Custom requests</h2>
      <p>Can’t find what you’re looking for? Ask us about a product, bulk purchase, souvenirs or gifts.</p>
      {url ? (
        <a
          target="_blank"
          rel="noopener noreferrer"
          className="mt-3 inline-block font-bold underline"
          href={url}
        >
          Chat with us on WhatsApp <span aria-hidden="true">↗</span>
        </a>
      ) : config.isPending ? (
        <p role="status">Loading WhatsApp contact…</p>
      ) : config.isError ? (
        <button className="underline" onClick={() => void config.refetch()}>
          Retry WhatsApp contact
        </button>
      ) : (
        <p>Custom enquiries are currently unavailable.</p>
      )}
      <p className="mt-2 text-sm">
        We’ll check whether we can source it, how much it costs and when it could arrive. Sending us a request doesn’t place an order.
      </p>
    </section>
  );
}
const faq = [
  [
    "Shopping",
    "How do I choose a variant?",
    "Select a colour or size and review its available purchase options. Check the minimum for your chosen option.",
  ],
  [
    "Shopping",
    "When do preorders close?",
    "Check the order deadline in Lagos time on your selected offer. Pay before the earlier of that deadline and your quote expiry.",
  ],
  [
    "Shopping",
    "How do group buys qualify?",
    "For a pooled group buy, we count everyone’s eligible units together. For an individual target, one eligible order must reach it before we include smaller eligible orders.",
  ],
  [
    "Payments",
    "Can I pay a deposit?",
    "We require full payment for items in stock. At checkout, we show the minimum and remaining balance for eligible preorders and group buys. Pay for selected orders together and track each balance separately.",
  ],
  [
    "Payments",
    "Is international shipping included?",
    "Stock has no separate international shipping. Check the charge per unit and the order summary for other options.",
  ],
  [
    "Collection",
    "Where do I collect?",
    "We offer pickup only. Wait until we confirm your order is ready, pay any balance and bring your order reference. " +
    (pickup ?? ""),
  ],
  [
    "Collection",
    "How do I track a purchase?",
    "Use My Orders on the checkout device, or Track order with your reference and phone.",
  ],
  [
    "Support",
    "How do I request a refund?",
    "Send us your order reference. We’ll explain your refund options and only move your credit to another batch with your agreement.",
  ],
  [
    "Support",
    "Can I request something else?",
    "Tell us what you need on WhatsApp. We’ll check availability and confirm the price.",
  ],
];
export function Questions({ compact = false }: { compact?: boolean }) {
  const { data } = useStoreConfig();
  const [q, set] = useState("");
  const matches = faq
    .slice(0, compact ? 4 : undefined)
    .filter((row) => row.join(" ").toLowerCase().includes(q.trim().toLowerCase()));
  return (
    <section className="my-6 space-y-3">
      <h2 className="text-2xl font-bold">Shopping questions</h2>
      {!compact && (
        <input
          className="w-full rounded-lg border p-3"
          type="search"
          aria-label="Search questions"
          placeholder="Search questions"
          value={q}
          onChange={(e) => set(e.target.value)}
        />
      )}
      {!matches.length && <p role="status">No matching questions. Try another search.</p>}
      {[...new Set(matches.map((r) => r[0]))].map((group) => (
        <div key={group}>
          <h3 className="py-2 font-bold">{group}</h3>
          {matches
            .filter((r) => r[0] === group)
            .map(([, question, answer]) => (
              <details className="border-b py-3" key={question}>
                <summary className="cursor-pointer font-medium">{question}</summary>
                <p className="mt-2">{answer}</p>
              </details>
            ))}
        </div>
      ))}
      <div className="flex flex-wrap gap-4 underline">
        <Link href="/terms">Purchase guide</Link>
        <Link href="/refunds">Refunds</Link>
        <Link href="/orders/track">Track order</Link>
        <SupportLinks config={data} />
      </div>
    </section>
  );
}
export function PolicyText({ name }: { name: Policy }) {
  const q = useStoreConfig(),
    doc = q.data?.documents[name];
  if (q.isError) return <StoreError message="Policy unavailable." retry={() => void q.refetch()} />;
  if (!doc) return <StoreLoading />;
  return (
    <article className="space-y-6">
      <p className="rounded-lg bg-[var(--butter)] p-3">
        {doc.published ? "Effective " + doc.effective : "This policy isn’t in effect yet. Contact us if you have questions."}
      </p>
      {doc.sections.map(([heading, body], i) => (
        <section key={heading} id={name + "-" + i}>
          <h2 className="mb-2 text-xl font-bold">{heading}</h2>
          <p>{body}</p>
        </section>
      ))}
      <Link className="underline" href="/faq">
        Purchase guide, collection and support
      </Link>
      <SupportLinks config={q.data} />
    </article>
  );
}
export function CategoryBrowser({ drawer = false }: { drawer?: boolean }) {
  const query = usePublicQuery<Category[]>(["categories"], "/categories"),
    [q, set] = useState(""),
    [page, go] = useState(0),
    [letter, pick] = useState("");
  const rows = query.data ?? [],
    matches = rows
      .filter(
        (c) =>
          c.name.toLowerCase().includes(q.trim().toLowerCase()) && c.name.toUpperCase().startsWith(letter),
      )
      .sort((a, b) => a.name.localeCompare(b.name));
  return (
    <div className="space-y-4">
      <input
        type="search"
        aria-label="Find categories"
        className="w-full rounded-lg border bg-white p-3"
        placeholder="Find categories"
        value={q}
        onChange={(e) => {
          set(e.target.value);
          go(0);
        }}
      />
      {!drawer && (
        <div className="flex flex-wrap gap-1">
          {["", ...new Set(rows.map((c) => c.name[0].toUpperCase()).sort())].map((c) => (
            <button
              key={c}
              className="rounded p-2 aria-pressed:bg-[var(--primary)] aria-pressed:text-white"
              aria-pressed={letter === c}
              onClick={() => {
                pick(c);
                go(0);
              }}
            >
              {c || "All"}
            </button>
          ))}
        </div>
      )}
      {query.isError ? (
        <StoreError message="Categories unavailable." retry={() => void query.refetch()} />
      ) : query.isPending ? (
        <StoreLoading />
      ) : !matches.length ? (
        <p>No matching categories.</p>
      ) : (
        <div className={drawer ? "grid gap-3" : "grid gap-3 sm:grid-cols-2 lg:grid-cols-3"}>
          {matches.slice(page * 18, page * 18 + 18).map((c) => (
            <article key={c.id} className="min-w-0 rounded-xl bg-white p-3">
              <Link className="flex items-center gap-3" href={"/shop?category=" + encodeURIComponent(c.slug)}>
                <Photo className="size-14 shrink-0 rounded" src={c.image_url ?? undefined} alt="" />
                <span className="min-w-0 break-words">
                  <strong>{c.name}</strong> · {c.product_count}
                  <small className="block">{c.description}</small>
                </span>
              </Link>
              {rows
                .filter((child) => child.parent_id === c.id)
                .map((child) => (
                  <Link
                    key={child.id}
                    className="mr-3 inline-block break-all text-sm underline"
                    href={"/shop?category=" + child.slug}
                  >
                    {child.name}
                  </Link>
                ))}
            </article>
          ))}
        </div>
      )}
      {matches.length > 18 && (
        <div className="flex justify-between">
          <button disabled={!page} onClick={() => go(page - 1)}>
            Previous
          </button>
          {page + 1} / {Math.ceil(matches.length / 18)}
          <button disabled={(page + 1) * 18 >= matches.length} onClick={() => go(page + 1)}>
            Next
          </button>
        </div>
      )}
    </div>
  );
}
const recent = "sph-viewed";
function read() {
  try {
    const data = JSON.parse(localStorage.getItem(recent) ?? "[]");
    return Array.isArray(data)
      ? data.filter((s): s is string => typeof s === "string" && /^[a-z0-9-]{1,180}$/.test(s)).slice(0, 8)
      : [];
  } catch {
    return [];
  }
}


export function Remember({ slug }: { slug: string }) {
  useEffect(() => {
    try {
      localStorage.setItem(recent, JSON.stringify([slug, ...read().filter((s) => s !== slug)].slice(0, 8)));
    } catch {
      /* optional history */
    }
  }, [slug]);
  return null;
}
export function Recent({ exclude }: { exclude: string[] }) {
  const [slugs, set] = useState<string[]>([]);
  useEffect(() => set(read()), []);
  const queries = useQueries({
    queries: slugs
      .filter((s) => !exclude.includes(s))
      .map((slug) => ({
        queryKey: ["public", "product", slug],
        queryFn: () => publicRequest<ProductDetail>("/products/" + slug),
        retry: false,
      })),
  });
  const items = queries.flatMap((q) => (!q.isError && q.data?.offers.length ? [q.data] : [])).slice(0, 4);
  return items.length ? (
    <>
      <h2 className="my-4 text-xl font-bold">Recently viewed</h2>
      <div className={grid}>
        {items.map((p) => (
          <ProductCard key={p.id} item={p} />
        ))}
      </div>
    </>
  ) : null;
}

export function Footer() {
  const { data } = useStoreConfig();
  return (
    <footer id="help" className="mt-12 bg-[var(--primary)] text-sm text-white">
      <StoreContainer className="grid gap-6 py-9 sm:grid-cols-2 lg:grid-cols-4">
        <section>
          <strong className="text-lg">SPH Market</strong>
          <p className="my-2">Pickup only {pickup}</p>
          <SupportLinks config={data} />
          <Link href="/login" className="mt-4 block text-xs underline">
            Login
          </Link>
        </section>
        {Object.entries({
          Shop: [
            ["Shop all", "/shop"],
            ["Categories", "/categories"],
            ["Preorders", "/shop?purchase_type=preorder"],
            ["Group buys", "/shop?purchase_type=moq"],
            ["Custom requests", requestUrl(data) ?? "/faq#custom"],
          ],
          "Orders & help": [
            ["My Orders", "/my-orders"],
            ["Track order", "/orders/track"],
            ["Payment guide", "/terms#terms-4"],
            ["Pickup", "/terms#terms-5"],
            ["FAQ", "/faq"],
          ],
          "About & policies": [
            ["Procurement guide", "/terms#terms-2"],
            ["Terms and Conditions", "/terms"],
            ["Privacy", "/privacy"],
            ["Refund Policy", "/refunds"],
          ],
        }).map(([title, links]) => (
          <details key={title} open>
            <summary className="cursor-pointer font-bold">{title}</summary>
            {links.map(([label, url]) => (
              <Link className="mt-2 block hover:underline" key={url} href={url} target={url.startsWith("https://") ? "_blank" : undefined} rel="noopener noreferrer">
                {label}
              </Link>
            ))}
          </details>
        ))}
      </StoreContainer>
    </footer>
  );
}
