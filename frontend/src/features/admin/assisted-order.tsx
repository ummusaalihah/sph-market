"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { ProductDetail, Quote } from "@/features/storefront/contracts";
import { DateText, ErrorNotice, FormField, Money, QueryPanel, SearchBox, useAdminMutation, useAllowed, useResource, type Page } from "./shared";

interface ProductChoice { id: string; name: string; slug: string }
interface CustomerChoice { id: string; full_name: string; phone_number: string; email: string }
interface Line { offerId: string; product: string; variant: string; type: string; quantity: number; minimum: number }
interface Created { orders: { id: string; reference: string; total_amount: string }[] }

export function AssistedOrder({ done, initialCustomerId }: { done: (created: Created) => void; initialCustomerId?: string | null }) {
  const canSearchCustomers = useAllowed("customers.read");
  const [productSearch, setProductSearch] = useState("");
  const [product, setProduct] = useState<ProductChoice | null>(null);
  const [variantId, setVariantId] = useState("");
  const [offerId, setOfferId] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [lines, setLines] = useState<Line[]>([]);
  const [customerSearch, setCustomerSearch] = useState("");
  const [customer, setCustomer] = useState<CustomerChoice | null>(null);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [note, setNote] = useState("");
  const [quote, setQuote] = useState<Quote | null>(null);
  const [selectedGroups, setSelectedGroups] = useState<string[]>([]);
  const [key, setKey] = useState<string | null>(null);
  const action = useAdminMutation();
  const products = useResource<Page<ProductChoice>>(["assisted-products", productSearch], `/products?availability=available&limit=20&search=${encodeURIComponent(productSearch)}`);
  const detail = useResource<ProductDetail>(["assisted-product", product?.slug], product ? `/products/${product.slug}` : null);
  const customers = useResource<Page<CustomerChoice>>(["assisted-customers", customerSearch], canSearchCustomers && customerSearch.trim().length >= 2 ? `/customers?search=${encodeURIComponent(customerSearch)}&limit=10` : null);
  const initialCustomer = useResource<CustomerChoice>(["assisted-customer", initialCustomerId], canSearchCustomers && initialCustomerId ? `/customers/${initialCustomerId}` : null);
  useEffect(() => { if (initialCustomer.data) { setCustomer(initialCustomer.data); setName(initialCustomer.data.full_name); setPhone(initialCustomer.data.phone_number); setEmail(initialCustomer.data.email); } }, [initialCustomer.data]);
  const variants = detail.data?.variants ?? [];
  const offers = detail.data?.offers.filter(item => item.variant_id === variantId) ?? [];
  const chosenOffer = offers.find(item => item.id === offerId);

  function invalidateQuote() { setQuote(null); setSelectedGroups([]); setKey(null); }
  function chooseCustomer(row: CustomerChoice) { setCustomer(row); setName(row.full_name); setPhone(row.phone_number); setEmail(row.email); setKey(null); }
  function addLine() {
    if (!product || !detail.data || !chosenOffer) return;
    const amount = Number(quantity);
    if (!Number.isInteger(amount) || amount < chosenOffer.min_order_quantity || amount > 10000) return;
    const variant = variants.find(item => item.id === variantId);
    setLines(previous => {
      const existing = previous.find(item => item.offerId === offerId);
      return existing ? previous.map(item => item.offerId === offerId ? { ...item, quantity: item.quantity + amount } : item) : [...previous, { offerId, product: product.name, variant: variant?.name ?? "", type: chosenOffer.purchase_type, quantity: amount, minimum: chosenOffer.min_order_quantity }];
    });
    invalidateQuote();
  }
  async function getQuote() {
    const result = await action.execute<Quote>({ path: "/checkout/quote", method: "POST", body: { items: lines.map(item => ({ offer_id: item.offerId, quantity: item.quantity })), fulfilment_method: "pickup" } });
    if (result) { setQuote(result); setSelectedGroups(result.groups.map(group => group.key)); setKey(crypto.randomUUID()); }
  }
  async function create() {
    if (!quote || !selectedGroups.length) return;
    const requestKey = key ?? crypto.randomUUID();
    setKey(requestKey);
    const result = await action.execute<Created>({ path: "/admin/orders", method: "POST", body: { quote_token: quote.quote_token, selected_groups: selectedGroups, customer: { full_name: name.trim(), phone_number: phone.trim(), email: email.trim(), whatsapp_consent: false }, idempotency_key: requestKey, customer_note: note.trim() || null }, confirm: `Create ${selectedGroups.length} order ${selectedGroups.length === 1 ? "group" : "groups"} for ${name}? Payment is still required.` });
    if (result) done(result);
  }
  return <Card className="space-y-6">
    <div><h3 className="text-lg font-semibold">Create staff-assisted order</h3><p className="text-sm text-muted">Choose products, confirm the customer, then review the live quote. Pickup is the current fulfilment option.</p></div>
    <section className="space-y-3"><h4 className="font-semibold">1. Products</h4><SearchBox value={productSearch} onChange={setProductSearch} placeholder="Search published products" /><QueryPanel query={products} empty="No available products match the search.">{page => <div className="grid max-h-48 gap-1 overflow-y-auto">{page.items.map(row => <button type="button" key={row.id} onClick={() => { setProduct(row); setVariantId(""); setOfferId(""); }} className={`rounded-lg border p-2 text-left text-sm ${product?.id === row.id ? "border-brand bg-blue-50" : "border-line hover:bg-canvas"}`}>{row.name}</button>)}</div>}</QueryPanel>
      {product && <QueryPanel query={detail}>{data => <div className="grid gap-3 sm:grid-cols-3"><FormField label="Variant"><select aria-label="Variant" required className="w-full rounded-lg border border-line p-2.5" value={variantId} onChange={event => { setVariantId(event.target.value); setOfferId(""); }}><option value="">Choose variant</option>{data.variants.map(row => <option value={row.id} key={row.id}>{row.name} · {row.sku}</option>)}</select></FormField><FormField label="Purchase option"><select aria-label="Purchase option" required className="w-full rounded-lg border border-line p-2.5" value={offerId} onChange={event => { setOfferId(event.target.value); setQuantity(String(offers.find(item => item.id === event.target.value)?.min_order_quantity ?? 1)); }}><option value="">Choose option</option>{offers.map(row => <option value={row.id} key={row.id}>{row.purchase_type.replaceAll("_", " ")} · ₦{row.selling_price} · min {row.min_order_quantity}</option>)}</select></FormField><FormField label="Quantity"><Input type="number" min={chosenOffer?.min_order_quantity ?? 1} max="10000" value={quantity} onChange={event => setQuantity(event.target.value)} /></FormField><Button type="button" className="sm:col-span-3 sm:justify-self-start" disabled={!chosenOffer || Number(quantity) < (chosenOffer.min_order_quantity ?? 1)} onClick={addLine}>Add item</Button></div>}</QueryPanel>}</section>
    {lines.length > 0 && <section className="space-y-3"><h4 className="font-semibold">Selected items</h4>{lines.map(line => <div key={line.offerId} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line p-3 text-sm"><span>{line.product} · {line.variant} · {line.type.replaceAll("_", " ")}</span><div className="flex items-center gap-2"><Input className="w-24" type="number" aria-label={`Quantity for ${line.product}`} min={line.minimum} value={line.quantity} onChange={event => { const value = Number(event.target.value); if (Number.isInteger(value) && value >= line.minimum && value <= 10000) { setLines(previous => previous.map(item => item.offerId === line.offerId ? { ...item, quantity: value } : item)); invalidateQuote(); } }} /><Button variant="outline" onClick={() => { setLines(previous => previous.filter(item => item.offerId !== line.offerId)); invalidateQuote(); }}>Remove</Button></div></div>)}<Button onClick={() => void getQuote()} disabled={action.pending}>Get live quote</Button></section>}
    {quote && <section className="space-y-3"><h4 className="font-semibold">2. Review order groups</h4><p className="text-sm text-muted">Different purchase types, batches and campaigns become separate orders. Quote expires <DateText value={quote.expires_at} />.</p>{quote.groups.map(group => <label key={group.key} className="flex items-start gap-3 rounded-lg border border-line p-3 text-sm"><input type="checkbox" checked={selectedGroups.includes(group.key)} onChange={event => { setSelectedGroups(previous => event.target.checked ? [...previous, group.key] : previous.filter(value => value !== group.key)); setKey(null); }} /><span><strong>{group.purchase_type.replaceAll("_", " ")}</strong> · {group.items.map(item => `${item.product_name} × ${item.quantity}`).join(", ")}<span className="mt-1 block">Subtotal <Money value={group.subtotal} /> · shipping <Money value={group.shipping_total} /> · total <strong><Money value={group.total_amount} /></strong> · minimum payment <Money value={group.required_initial_payment} /></span></span></label>)}</section>}
    {quote && <section className="space-y-3"><h4 className="font-semibold">3. Customer and confirmation</h4>{canSearchCustomers && <><SearchBox value={customerSearch} onChange={setCustomerSearch} placeholder="Find existing customer by name or phone" />{customerSearch.trim().length >= 2 && <QueryPanel query={customers} empty="No matching customer. Enter contact details below.">{page => <div className="grid max-h-40 gap-1 overflow-y-auto">{page.items.map(row => <button type="button" key={row.id} onClick={() => chooseCustomer(row)} className="rounded-lg border border-line p-2 text-left text-sm hover:bg-canvas">{row.full_name} · {row.phone_number}</button>)}</div>}</QueryPanel>}{customer && <p className="text-sm text-brand">Selected existing customer: {customer.full_name}</p>}</>}<div className="grid gap-3 sm:grid-cols-3"><FormField label="Full name"><Input required value={name} onChange={event => { setName(event.target.value); setCustomer(null); setKey(null); }} /></FormField><FormField label="Phone"><Input required type="tel" value={phone} onChange={event => { setPhone(event.target.value); setCustomer(null); setKey(null); }} /></FormField><FormField label="Email"><Input required type="email" value={email} onChange={event => { setEmail(event.target.value); setCustomer(null); setKey(null); }} /></FormField></div><FormField label="Customer note"><textarea className="min-h-20 w-full rounded-lg border border-line p-2.5" value={note} onChange={event => { setNote(event.target.value); setKey(null); }} /></FormField><Button disabled={action.pending || !selectedGroups.length || !name.trim() || !phone.trim() || !email.trim() || Date.parse(quote.expires_at) <= Date.now()} onClick={() => void create()}>Confirm and create orders</Button></section>}
    <ErrorNotice error={action.error} />
  </Card>;
}
