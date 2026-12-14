"use client";

import { useState } from "react";
import { productSchema } from "./contracts";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { DataTable, ErrorNotice, FormActions, FormField, Pager, PermissionAction, QueryPanel, SearchBox, SectionHeading, Status, Tabs, useAdminMutation, useAllowed, useResource, type Page } from "./shared";

interface Product { id: string; name: string; slug: string; description: string | null; category_id: string | null; is_active: boolean }
interface Category { id: string; name: string; slug: string; description: string | null; is_active: boolean }
interface Variant { id: string; sku: string; name: string; attributes: Record<string, string>; is_active: boolean }
interface ImageRef { id: string; image_url: string; storage_key: string; alt_text: string | null; sort_order: number }
interface PublicProduct extends Product { images: ImageRef[] }

export function CataloguePage() {
  const [tab, setTab] = useState("Products");
  return <div className="space-y-6"><SectionHeading title="Products and categories" description="Manage the catalogue and publication readiness." /><Tabs items={["Products", "Categories"]} current={tab} onChange={setTab} />{tab === "Products" ? <Products /> : <Categories />}</div>;
}

function Products() {
  const canRead = useAllowed("products.read");
  const canCategories = useAllowed("categories.manage");
  const canVariants = useAllowed("variants.manage");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const params = new URLSearchParams({ limit: "20", offset: String(offset) });
  if (search) params.set("search", search);
  const products = useResource<Page<Product>>(["products", search, offset], canRead ? `/admin/products?${params}` : null);
  const categories = useResource<Category[]>(["categories"], canCategories ? "/admin/categories" : null);
  const detail = useResource<Product>(["product", selected], selected ? `/admin/products/${selected}` : null);
  const variants = useResource<Variant[]>(["variants", selected], selected && canVariants ? `/admin/products/${selected}/variants` : null);
  const publicDetail = useResource<PublicProduct>(["public-product", detail.data?.slug], detail.data?.is_active ? `/products/${detail.data.slug}` : null);
  const action = useAdminMutation();
  if (!canRead) return <Card role="alert">Product access is unavailable for this account.</Card>;
  return <div className="space-y-5">
    <div className="flex flex-wrap justify-between gap-3"><SearchBox value={search} onChange={value => { setSearch(value); setOffset(0); }} placeholder="Search product names" /><PermissionAction permission="products.create"><Button onClick={() => { setSelected(null); setEditing(true); }}>New product</Button></PermissionAction></div>
    {editing && <ProductEditor product={selected ? detail.data : undefined} categories={categories.data ?? []} cancel={() => setEditing(false)} onSaved={product => { setEditing(false); setSelected(product.id); }} />}
    <QueryPanel query={products} empty="No products match this search.">{page => <><DataTable rows={page.items} onSelect={row => { setSelected(row.id); setEditing(false); }} columns={[{ accessorKey: "name", header: "Product" }, { accessorKey: "slug", header: "Slug" }, { accessorKey: "is_active", header: "Publication", cell: ({ row }) => <Status value={row.original.is_active} /> }]} /><Pager page={page} onChange={setOffset} /></>}</QueryPanel>
    {selected && <QueryPanel query={detail}>{product => <Card className="space-y-5"><div className="flex flex-wrap justify-between gap-3"><div><h3 className="text-xl font-bold">{product.name}</h3><p className="text-sm text-muted">{product.slug} · {product.id}</p></div><Status value={product.is_active} /></div><p className="text-sm">{product.description || "No description."}</p><div className="flex flex-wrap gap-2"><PermissionAction permission="products.update"><Button variant="outline" onClick={() => setEditing(true)}>Edit product</Button></PermissionAction><PermissionAction permission="products.publish"><Button disabled={action.pending} onClick={() => void action.execute({ path: `/admin/products/${product.id}/status`, method: "PATCH", body: { is_active: !product.is_active }, confirm: product.is_active ? "Deactivate this product?" : "Publish this product? It needs an eligible active offer and an active category." })}>{product.is_active ? "Deactivate" : "Publish"}</Button></PermissionAction></div><ErrorNotice error={action.error} /><p className="text-xs text-muted">Publication requires an active category (when assigned), an active variant and an eligible active offer. Backend validation decides eligibility.</p>
      <ProductVariants productId={product.id} variants={variants} />
      <ProductImages product={product} images={publicDetail.data?.images} />
    </Card>}</QueryPanel>}
  </div>;
}

function ProductEditor({ product, categories, cancel, onSaved }: { product?: Product; categories: Category[]; cancel: () => void; onSaved: (product: Product) => void }) {
  const [name, setName] = useState(product?.name ?? ""); const [slug, setSlug] = useState(product?.slug ?? ""); const [categoryId, setCategoryId] = useState(product?.category_id ?? ""); const [description, setDescription] = useState(product?.description ?? ""); const [validation, setValidation] = useState<string | null>(null);
  const action = useAdminMutation();
  async function save(event: React.FormEvent) {
    event.preventDefault(); const parsed = productSchema.safeParse({ name, slug, category_id: categoryId, description });
    if (!parsed.success) { setValidation("Enter a name and a lowercase hyphenated slug."); return; }
    setValidation(null);
    const result = await action.execute<Product>({ path: product ? `/admin/products/${product.id}` : "/admin/products", method: product ? "PATCH" : "POST", body: { name: parsed.data.name, slug: parsed.data.slug, category_id: categoryId || null, description: description || null } });
    if (result) onSaved(result);
  }
  return <Card><h3 className="mb-4 font-bold">{product ? "Edit product" : "New product"}</h3><form onSubmit={save} className="grid gap-4 sm:grid-cols-2"><FormField label="Name"><Input required value={name} onChange={e => setName(e.target.value)} /></FormField><FormField label="Slug"><Input required value={slug} onChange={e => setSlug(e.target.value)} placeholder="product-name" /></FormField><FormField label="Category"><select className="w-full rounded-lg border border-line bg-surface p-2.5" value={categoryId} onChange={e => setCategoryId(e.target.value)}><option value="">No category</option>{categories.map(category => <option key={category.id} value={category.id}>{category.name}</option>)}</select></FormField><FormField label="Description"><Input value={description} onChange={e => setDescription(e.target.value)} /></FormField><div className="sm:col-span-2 space-y-3"><ErrorNotice error={validation ?? action.error} /><FormActions pending={action.pending} cancel={cancel} /></div></form></Card>;
}

function Categories() {
  const allowed = useAllowed("categories.manage"); const query = useResource<Category[]>(["categories"], allowed ? "/admin/categories" : null);
  const [selected, setSelected] = useState<Category | null>(null); const [open, setOpen] = useState(false);
  if (!allowed) return <Card role="alert">Category management is unavailable for this account.</Card>;
  return <div className="space-y-4"><Button onClick={() => { setSelected(null); setOpen(true); }}>New category</Button>{open && <CategoryEditor key={selected?.id ?? "new"} category={selected} cancel={() => setOpen(false)} saved={() => setOpen(false)} />}<QueryPanel query={query}>{rows => <DataTable rows={rows} onSelect={row => { setSelected(row); setOpen(true); }} columns={[{ accessorKey: "name", header: "Name" }, { accessorKey: "slug", header: "Slug" }, { accessorKey: "is_active", header: "Status", cell: ({ row }) => <Status value={row.original.is_active} /> }]} />}</QueryPanel></div>;
}

function CategoryEditor({ category, cancel, saved }: { category: Category | null; cancel: () => void; saved: () => void }) {
  const [name, setName] = useState(category?.name ?? ""); const [slug, setSlug] = useState(category?.slug ?? ""); const [description, setDescription] = useState(category?.description ?? ""); const [active, setActive] = useState(category?.is_active ?? true); const action = useAdminMutation();
  async function save(event: React.FormEvent) { event.preventDefault(); const result = await action.execute<Category>({ path: category ? `/admin/categories/${category.id}` : "/admin/categories", method: category ? "PATCH" : "POST", body: { name, slug, description: description || null, ...(category ? { is_active: active } : {}) } }); if (result) saved(); }
  return <Card><h3 className="mb-3 font-bold">{category ? "Edit category" : "New category"}</h3><form onSubmit={save} className="grid gap-4 sm:grid-cols-2"><FormField label="Name"><Input required value={name} onChange={e => setName(e.target.value)} /></FormField><FormField label="Slug"><Input required pattern="[a-z0-9]+(-[a-z0-9]+)*" value={slug} onChange={e => setSlug(e.target.value)} /></FormField><FormField label="Description"><Input value={description} onChange={e => setDescription(e.target.value)} /></FormField>{category && <FormField label="Active"><input type="checkbox" checked={active} onChange={e => setActive(e.target.checked)} /></FormField>}<div className="sm:col-span-2 space-y-3"><ErrorNotice error={action.error} /><FormActions pending={action.pending} cancel={cancel} /></div></form></Card>;
}

function ProductVariants({ productId, variants }: { productId: string; variants: ReturnType<typeof useResource<Variant[]>> }) {
  const allowed = useAllowed("variants.manage"); const [selected, setSelected] = useState<Variant | null>(null); const [open, setOpen] = useState(false);
  if (!allowed) return null;
  return <div className="space-y-3 border-t border-line pt-5"><div className="flex items-center justify-between"><h4 className="font-semibold">Variants</h4><Button variant="outline" onClick={() => { setSelected(null); setOpen(true); }}>Add variant</Button></div>{open && <VariantEditor key={selected?.id ?? "new"} productId={productId} variant={selected} cancel={() => setOpen(false)} saved={() => setOpen(false)} />}<QueryPanel query={variants} empty="No variants yet.">{rows => <DataTable rows={rows} onSelect={row => { setSelected(row); setOpen(true); }} columns={[{ accessorKey: "sku", header: "SKU" }, { accessorKey: "name", header: "Name" }, { id: "attributes", header: "Attributes", cell: ({ row }) => JSON.stringify(row.original.attributes) }, { accessorKey: "is_active", header: "Status", cell: ({ row }) => <Status value={row.original.is_active} /> }]} />}</QueryPanel></div>;
}

function VariantEditor({ productId, variant, cancel, saved }: { productId: string; variant: Variant | null; cancel: () => void; saved: () => void }) {
  const [sku, setSku] = useState(variant?.sku ?? ""); const [name, setName] = useState(variant?.name ?? ""); const [attributes, setAttributes] = useState(JSON.stringify(variant?.attributes ?? {})); const [active, setActive] = useState(variant?.is_active ?? true); const [validation, setValidation] = useState<string | null>(null); const action = useAdminMutation();
  async function save(event: React.FormEvent) { event.preventDefault(); let parsed: Record<string, string>; try { const value: unknown = JSON.parse(attributes); if (!value || Array.isArray(value) || typeof value !== "object" || !Object.values(value).every(item => typeof item === "string")) throw new Error(); parsed = value as Record<string, string>; } catch { setValidation("Attributes must be a JSON object of text values."); return; } setValidation(null); const result = await action.execute<Variant>({ path: variant ? `/admin/variants/${variant.id}` : `/admin/products/${productId}/variants`, method: variant ? "PATCH" : "POST", body: { sku, name, attributes: parsed, ...(variant ? { is_active: active } : {}) } }); if (result) saved(); }
  return <form onSubmit={save} className="space-y-3 rounded-lg bg-canvas p-4"><div className="grid gap-3 sm:grid-cols-2"><FormField label="SKU"><Input required value={sku} onChange={e => setSku(e.target.value)} /></FormField><FormField label="Name"><Input required value={name} onChange={e => setName(e.target.value)} /></FormField><FormField label="Attributes JSON" hint='Example: {"color":"blue"}'><Input value={attributes} onChange={e => setAttributes(e.target.value)} /></FormField>{variant && <FormField label="Active"><input type="checkbox" checked={active} onChange={e => setActive(e.target.checked)} /></FormField>}</div><ErrorNotice error={validation ?? action.error} /><FormActions pending={action.pending} cancel={cancel} /></form>;
}

function ProductImages({ product, images }: { product: Product; images?: ImageRef[] }) {
  const allowed = useAllowed("product_images.manage"); const [url, setUrl] = useState(""); const [key, setKey] = useState(""); const [alt, setAlt] = useState(""); const action = useAdminMutation();
  if (!allowed) return null;
  async function save(event: React.FormEvent) { event.preventDefault(); const result = await action.execute<ImageRef>({ path: `/admin/products/${product.id}/images`, method: "POST", body: { image_url: url, storage_key: key, alt_text: alt || null, sort_order: 0 } }); if (result) { setUrl(""); setKey(""); setAlt(""); } }
  return <div className="space-y-3 border-t border-line pt-5"><h4 className="font-semibold">Image references</h4><p className="text-xs text-muted">The API lists images only for published products. Existing references for unpublished products cannot be listed yet.</p>{images?.map(image => <ImageRow key={image.id} image={image} />)}<form onSubmit={save} className="grid gap-3 sm:grid-cols-3"><FormField label="Image URL"><Input required value={url} onChange={e => setUrl(e.target.value)} /></FormField><FormField label="Storage key"><Input required value={key} onChange={e => setKey(e.target.value)} /></FormField><FormField label="Alt text"><Input value={alt} onChange={e => setAlt(e.target.value)} /></FormField><div className="sm:col-span-3"><ErrorNotice error={action.error} /><Button type="submit" disabled={action.pending}>Add image reference</Button></div></form></div>;
}

function ImageRow({ image }: { image: ImageRef }) {
  const [alt, setAlt] = useState(image.alt_text ?? ""); const [order, setOrder] = useState(String(image.sort_order)); const action = useAdminMutation();
  return <div className="space-y-2 rounded-lg border border-line p-3 text-sm"><p className="break-all text-muted">{image.image_url}</p><div className="flex flex-wrap items-end gap-2"><FormField label="Alt text"><Input value={alt} onChange={e => setAlt(e.target.value)} /></FormField><FormField label="Sort order"><Input type="number" min="0" value={order} onChange={e => setOrder(e.target.value)} /></FormField><Button variant="outline" onClick={() => void action.execute({ path: `/admin/images/${image.id}`, method: "PATCH", body: { alt_text: alt || null, sort_order: Number(order) } })}>Save image</Button><Button variant="outline" onClick={() => void action.execute({ path: `/admin/images/${image.id}`, method: "DELETE", confirm: "Remove this image reference?" })}>Remove</Button></div><ErrorNotice error={action.error} /></div>;
}
