"use client";

import {CatalogueBatch} from "./batch-tools";
import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import Image from "next/image";
import Link from "next/link";
import { api, ApiError } from "@/lib/api/client";
import { labels,selectStyle } from "./product-types";
import { productSchema, suggestSlug } from "./contracts";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { DataTable, ErrorNotice, FormActions, FormField, Money, Pager, PermissionAction, QueryPanel, SearchBox, SectionHeading, Status, Tabs, useAdminMutation, useAllowed, useResource, type Page } from "./shared";

interface Product { publication:string; available:boolean; purchase_options:string[]; id: string; name: string; slug: string; description: string | null; category_id: string | null; is_active: boolean; thumbnail_url?: string | null; variant_count?: number; offer_types?: string[]; price_min?: string | null; price_max?: string | null }
interface Category { featured:boolean;image_url:string|null;parent_id:string|null;sort_order:number;seo_title:string|null;seo_description:string|null; id: string; name: string; slug: string; description: string | null; is_active: boolean }
interface Variant { id: string; sku: string; name: string; attributes: Record<string, string>; is_active: boolean }
interface ImageRef { id: string; variant_id: string | null; image_url: string; storage_key: string; alt_text: string | null; sort_order: number }
interface ProductDetail extends Product { images: ImageRef[]; variants: Variant[] }

export function CataloguePage() {
  const [tab, setTab] = useState("Products");
  return <div className="space-y-6"><SectionHeading title="Products and categories" description="Manage the catalogue and publication readiness." /><Tabs items={["Products", "Categories"]} current={tab} onChange={setTab} />{tab === "Products" ? <Products /> : <Categories />}</div>;
}

function Products() {
  const [picked,pick]=useState<string[]>([])
  const assign=useAllowed("offers.create")
  const canRead = useAllowed("products.read");
  const canCategories = useAllowed("categories.manage");
  const canVariants = useAllowed("variants.manage");
  const [filters,setFilters]=useState({category_id:"",publication:"",purchase_option:""});
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const params = new URLSearchParams({ limit: "20", offset: String(offset) });
  if (search) params.set("search", search);
  for(const [key,value] of Object.entries(filters))if(value)params.set(key,value);
  const products = useResource<Page<Product>>(["products", search, offset,filters], canRead ? `/admin/products?${params}` : null);
  const categories = useResource<Category[]>([canCategories?"categories":"public-categories"], canCategories ? "/admin/categories" : "/categories");
  const detail = useResource<ProductDetail>(["product", selected], selected ? `/admin/products/${selected}` : null);
  const variants = useResource<Variant[]>(["variants", selected], selected && canVariants ? `/admin/products/${selected}/variants` : null);
  const action = useAdminMutation();
  async function removeProduct(product: Product) {
    const result = await action.execute({
      path: "/admin/products/" + product.id,
      method: "DELETE",
      confirm: `Delete “${product.name}” from the catalogue? It will no longer be for sale. Existing orders and inventory history will be kept.`,
    });
    if (!result) return;
    pick(ids => ids.filter(id => id !== product.id));
    if (selected === product.id) {
      setSelected(null);
      setEditing(false);
    }
    setOffset(0);
  }
  if (!canRead) return <Card role="alert">Product access is unavailable for this account.</Card>;
  return <div className="space-y-5">
    <div className="flex flex-wrap justify-between gap-3"><SearchBox value={search} onChange={value => { setSearch(value); setOffset(0); }} placeholder="Search product name or SKU" /><PermissionAction permission="products.create"><Button asChild><Link href="/products/new">Create product</Link></Button></PermissionAction></div>
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{(["category_id","publication","purchase_option"] as const).map((key,i)=><select key={key} className={selectStyle} aria-label={["Category","Publication","Purchase option"][i]} value={filters[key]} onChange={e=>{setFilters({...filters,[key]:e.target.value});setOffset(0)}}><option value="">{["All categories","All publication states","All purchase options"][i]}</option>{key==="category_id"?categories.data?.map(c=><option key={c.id} value={c.id}>{c.name}</option>):(key==="publication"?["draft","published","inactive"]:["in_stock","preorder","pooled","single_buyer"]).map(value=><option key={value} value={value}>{labels[value]??value[0].toUpperCase()+value.slice(1)}</option>)}</select>)}<Button variant="outline" onClick={()=>{setOffset(0);setSearch("");setFilters({category_id:"",publication:"",purchase_option:""})}}>Clear filters</Button></div>
    <ErrorNotice error={action.error}/>
    {editing && <ProductEditor product={selected ? detail.data : undefined} categories={categories.data ?? []} canCreateCategory={canCategories} cancel={() => setEditing(false)} onSaved={product => { setEditing(false); setSelected(product.id); }} />}
    {assign&&picked.length>0&&<CatalogueBatch key={picked.join()} products={picked} clear={()=>pick([])}/>}
    <QueryPanel query={products} empty={search||Object.values(filters).some(Boolean)?"No products match these filters. Clear filters to see more.":"No products yet. Create a product to start your catalogue."}>{page => <><DataTable rows={page.items} onSelect={row => { setSelected(row.id); setEditing(false); }} columns={[{ id: "product", header: "Product", cell: ({ row }) => <div className="flex items-center gap-3">{assign&&<input type="checkbox" aria-label={"Select "+row.original.name+" for batch"} checked={picked.includes(row.original.id)} onClick={e=>e.stopPropagation()} onChange={e=>pick(e.target.checked?[...picked,row.original.id]:picked.filter(id=>id!==row.original.id))}/>}<div className="flex h-12 w-12 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-canvas">{row.original.thumbnail_url ? <Image unoptimized src={row.original.thumbnail_url} alt="" width={48} height={48} className="h-full w-full object-cover" /> : <span className="text-xs text-muted">No image</span>}</div><div><p className="font-semibold">{row.original.name}</p><p className="text-xs text-muted">/{row.original.slug}</p></div></div> }, { id: "category", header: "Category", cell: ({ row }) => categories.data?.find(category => category.id === row.original.category_id)?.name ?? "—" }, { accessorKey: "variant_count", header: "Variants" }, { id: "offers", header: "Purchase options", cell: ({ row }) => row.original.purchase_options?.map(type => <span key={type} className="mr-1 inline-block rounded-full bg-blue-50 px-2 py-1 text-xs capitalize text-blue-800">{labels[type]}</span>) }, { id: "price", header: "Selling price", cell: ({ row }) => row.original.price_min ? <span><Money value={row.original.price_min}/>{row.original.price_max !== row.original.price_min && <> – <Money value={row.original.price_max}/></>}</span> : "Price not set" }, { accessorKey: "publication", header: "Publication", cell: ({ row }) => <><Status value={row.original.publication}/>{row.original.is_active&&!row.original.available&&<p className="mt-1 text-amber-800">Currently unavailable</p>}</> },
 {id:"actions",header:"Actions",cell:({row:{original:p}})=><div className="flex min-w-40 flex-wrap gap-2 text-brand" onClick={e=>e.stopPropagation()}><button onClick={()=>setSelected(p.id)}>View</button><PermissionAction permission="products.update"><Link href={"/products/"+p.id+"/edit"}>Edit</Link></PermissionAction><Link href={p.is_active?"/shop/"+p.slug:"/products/"+p.id+"/edit#review"}>Preview</Link><PermissionAction permission="products.publish"><button disabled={action.pending} onClick={()=>void action.execute({path:"/admin/products/"+p.id+"/status",method:"PATCH",body:{is_active:!p.is_active},confirm:p.is_active?"Unpublish and deactivate this product?":"Publish this product?"})}>{p.is_active?"Unpublish":"Publish"}</button></PermissionAction><PermissionAction permission="products.delete"><button className="text-red-700" disabled={action.pending} onClick={() => void removeProduct(p)}>Delete product</button></PermissionAction></div>}]} /><Pager page={page} onChange={setOffset} /></>}</QueryPanel>
    {selected && <QueryPanel query={detail}>{product => <Card className="space-y-5"><div className="flex flex-wrap justify-between gap-3"><div><h3 className="text-xl font-bold">{product.name}</h3><p className="text-sm text-muted">{product.slug} · {product.id}</p></div><Status value={product.is_active} /></div><p className="text-sm">{product.description || "No description."}</p><div className="flex flex-wrap gap-2"><PermissionAction permission="products.update"><Button variant="outline" asChild><Link href={`/products/${product.id}/edit`}>Edit product</Link></Button></PermissionAction><PermissionAction permission="products.publish"><Button disabled={action.pending} onClick={() => void action.execute({ path: `/admin/products/${product.id}/status`, method: "PATCH", body: { is_active: !product.is_active }, confirm: product.is_active ? "Deactivate this product?" : "Publish this product? It needs an eligible active offer and an active category." })}>{product.is_active ? "Deactivate" : "Publish"}</Button></PermissionAction></div><ErrorNotice error={action.error} /><p className="text-xs text-muted">Publication requires an active category (when assigned), an active variant and an eligible active offer. Backend validation decides eligibility.</p>
      <ProductVariants productId={product.id} variants={variants} />
      <ProductImages key={product.id} product={product} images={product.images} variants={product.variants} />
    </Card>}</QueryPanel>}
  </div>;
}

function ProductEditor({ product, categories, canCreateCategory, cancel, onSaved }: { product?: Product; categories: Category[]; canCreateCategory: boolean; cancel: () => void; onSaved: (product: Product) => void }) {
  const [name, setName] = useState(product?.name ?? ""); const [slug, setSlug] = useState(product?.slug ?? ""); const [slugEdited, setSlugEdited] = useState(Boolean(product)); const [categoryId, setCategoryId] = useState(product?.category_id ?? ""); const [description, setDescription] = useState(product?.description ?? ""); const [validation, setValidation] = useState<string | null>(null); const [newCategory, setNewCategory] = useState("");
  const action = useAdminMutation();
  async function save(event: React.FormEvent) {
    event.preventDefault(); const parsed = productSchema.safeParse({ name, slug, category_id: categoryId, description });
    if (!parsed.success) { setValidation("Enter a name and a lowercase hyphenated slug."); return; }
    setValidation(null);
    const result = await action.execute<Product>({ path: product ? `/admin/products/${product.id}` : "/admin/products", method: product ? "PATCH" : "POST", body: { name: parsed.data.name, slug: parsed.data.slug, category_id: categoryId || null, description: description || null } });
    if (result) onSaved(result);
  }
  return <Card><h3 className="mb-4 font-bold">{product ? "Edit product" : "New product"}</h3><form onSubmit={save} className="grid gap-4 sm:grid-cols-2"><FormField label="Name"><Input required value={name} onChange={e => { setName(e.target.value); if (!slugEdited) setSlug(suggestSlug(e.target.value)); }} /></FormField><FormField label="Page address" hint="Generated from the name. Changing a published address can break existing links."><Input required value={slug} onChange={e => { setSlugEdited(true); setSlug(e.target.value); }} placeholder="product-name" /></FormField><FormField label="Category"><select className="w-full rounded-lg border border-line bg-surface p-2.5" value={categoryId} onChange={e => setCategoryId(e.target.value)}><option value="">No category</option>{categories.map(category => <option key={category.id} value={category.id}>{category.name}</option>)}</select></FormField>{canCreateCategory && <div className="space-y-2"><FormField label="Create category here"><Input value={newCategory} onChange={e => setNewCategory(e.target.value)} placeholder="New category name" /></FormField><Button type="button" variant="outline" disabled={!newCategory.trim() || action.pending} onClick={async () => { const created = await action.execute<Category>({ path: "/admin/categories", method: "POST", body: { name: newCategory.trim(), slug: suggestSlug(newCategory), description: null } }); if (created) { setCategoryId(created.id); setNewCategory(""); } }}>Add category</Button></div>}<div className="sm:col-span-2"><FormField label="Description"><textarea className="min-h-24 w-full rounded-lg border border-line bg-surface p-2.5" value={description} onChange={e => setDescription(e.target.value)} /></FormField></div><div className="sm:col-span-2 space-y-3"><ErrorNotice error={validation ?? action.error} /><FormActions pending={action.pending} cancel={cancel} /></div></form></Card>;
}

function Categories() {
  const allowed = useAllowed("categories.manage"); const query = useResource<Category[]>(["categories"], allowed ? "/admin/categories" : null);
  const [selected, setSelected] = useState<Category | null>(null); const [open, setOpen] = useState(false);
  if (!allowed) return <Card role="alert">Category management is unavailable for this account.</Card>;
  return <div className="space-y-4"><Button onClick={() => { setSelected(null); setOpen(true); }}>New category</Button>{open && <CategoryEditor key={selected?.id ?? "new"} category={selected} cancel={() => setOpen(false)} saved={() => setOpen(false)} />}<QueryPanel query={query}>{rows => <DataTable rows={rows} onSelect={row => { setSelected(row); setOpen(true); }} columns={[{ accessorKey: "name", header: "Name" }, { accessorKey: "slug", header: "Slug" }, { accessorKey: "is_active", header: "Status", cell: ({ row }) => <Status value={row.original.is_active} /> }]} />}</QueryPanel></div>;
}

function CategoryEditor({ category, cancel, saved }: { category: Category | null; cancel: () => void; saved: () => void }) {
  const parents=useResource<Category[]>(["categories"],"/admin/categories");
  const [name, setName] = useState(category?.name ?? ""); const [slug, setSlug] = useState(category?.slug ?? ""); const [slugEdited, setSlugEdited] = useState(Boolean(category)); const [description, setDescription] = useState(category?.description ?? ""); const [active, setActive] = useState(category?.is_active ?? true); const action = useAdminMutation();
  async function save(event: React.FormEvent) { event.preventDefault(); if(!parents.data)return; const data=new FormData(event.currentTarget as HTMLFormElement); const result = await action.execute<Category>({ path: category ? `/admin/categories/${category.id}` : "/admin/categories", method: category ? "PATCH" : "POST", body: { name, slug, description: description || null, is_active:active, featured:data.has("featured"),sort_order:Number(data.get("sort")),parent_id:data.get("parent")||null,image_url:data.get("image")||null,seo_title:data.get("seo_title")||null,seo_description:data.get("seo_description")||null } }); if (result) saved(); }
  return <Card><h3 className="mb-3 font-bold">{category ? "Edit category" : "New category"}</h3><form onSubmit={save} className="grid gap-4 sm:grid-cols-2"><FormField label="Name"><Input required value={name} onChange={e => { setName(e.target.value); if (!slugEdited) setSlug(suggestSlug(e.target.value)); }} /></FormField><FormField label="Page address"><Input required pattern="[a-z0-9]+(-[a-z0-9]+)*" value={slug} onChange={e => { setSlugEdited(true); setSlug(e.target.value); }} /></FormField><div className="sm:col-span-2"><FormField label="Description"><textarea className="min-h-20 w-full rounded-lg border border-line p-2.5" value={description} onChange={e => setDescription(e.target.value)} /></FormField></div>{parents.isError&&<button type="button" className="underline" onClick={()=>void parents.refetch()}>Retry loading parent categories</button>}<FormField label="Parent category"><select name="parent" className="w-full rounded border p-2" key={parents.data?"loaded":"loading"} disabled={!parents.data} defaultValue={category?.parent_id??""}><option value="">None</option>{parents.data?.filter(c=>c.id!==category?.id).map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></FormField><FormField label="Image URL"><Input type="url" name="image" defaultValue={category?.image_url??""}/></FormField><FormField label="Sort order"><Input name="sort" type="number" min="0" required defaultValue={category?.sort_order??0}/></FormField><FormField label="SEO title"><Input name="seo_title" maxLength={150} defaultValue={category?.seo_title??""}/></FormField><FormField label="SEO description"><Input name="seo_description" maxLength={320} defaultValue={category?.seo_description??""}/></FormField><FormField label="Featured on homepage"><input type="checkbox" name="featured" defaultChecked={category?.featured}/></FormField>{<FormField label="Active"><input type="checkbox" checked={active} onChange={e => setActive(e.target.checked)} /></FormField>}<div className="sm:col-span-2 space-y-3"><ErrorNotice error={action.error} /><FormActions pending={action.pending} cancel={cancel} /></div></form></Card>;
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

function ProductImages({ product, images, variants }: { product: Product; images?: ImageRef[]; variants: Variant[] }) {
  const allowed = useAllowed("product_images.manage"); const [url, setUrl] = useState(""); const [key, setKey] = useState(""); const [alt, setAlt] = useState(""); const [variantId, setVariantId] = useState(""); const [file, setFile] = useState<File | null>(null); const [preview, setPreview] = useState(""); const [pending, setPending] = useState(false); const [uploadError, setUploadError] = useState<string | null>(null); const fileInput = useRef<HTMLInputElement>(null); const action = useAdminMutation(); const queryClient = useQueryClient();
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  if (!allowed) return null;
  async function save(event: React.FormEvent) { event.preventDefault(); const result = await action.execute<ImageRef>({ path: `/admin/products/${product.id}/images`, method: "POST", body: { image_url: url, storage_key: key, alt_text: alt || null, variant_id: variantId || null, sort_order: 0 } }); if (result) { setUrl(""); setKey(""); setAlt(""); } }
  async function upload(event: React.FormEvent) {
    event.preventDefault(); if (!file || pending) return;
    setUploadError(null); setPending(true);
    try {
      const body = new FormData(); body.append("file", file); if (alt.trim()) body.append("alt_text", alt.trim()); if (variantId) body.append("variant_id", variantId);
      await api.request(`/admin/products/${product.id}/images/upload`, { method: "POST", body }, { retryOnAuthRefresh: true });
      await queryClient.invalidateQueries({ queryKey: ["admin", "product", product.id] });
      setFile(null); setPreview(""); setAlt(""); if (fileInput.current) fileInput.current.value = "";
    } catch (failure) {
      setUploadError(failure instanceof ApiError ? `${failure.message}${failure.requestId ? ` (request ${failure.requestId})` : ""}` : "Image upload failed.");
    } finally { setPending(false); }
  }
  return <div className="space-y-4 border-t border-line pt-5"><h4 className="font-semibold">Product images</h4><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{images?.map(image => <ImageRow key={image.id} image={image} variantName={variants.find(variant => variant.id === image.variant_id)?.name ?? "All variants"} />)}</div>{!images?.length && <p className="text-sm text-muted">No images yet. Add one for the product preview.</p>}<FormField label="Show image for"><select className="w-full max-w-sm rounded-lg border border-line bg-surface p-2.5" value={variantId} onChange={event => setVariantId(event.target.value)}><option value="">All variants</option>{variants.map(variant => <option key={variant.id} value={variant.id}>{variant.name} · {variant.sku}</option>)}</select></FormField><form onSubmit={upload} className="space-y-3 rounded-lg bg-canvas p-4"><FormField label="Upload image" hint="JPEG, PNG or WebP, up to 5 MiB. The file is stored in the configured Cloudflare R2 bucket."><Input ref={fileInput} type="file" accept="image/jpeg,image/png,image/webp" required onChange={event => { const chosen = event.target.files?.[0] ?? null; setFile(chosen); setPreview(chosen ? URL.createObjectURL(chosen) : ""); }} /></FormField>{preview && <Image unoptimized src={preview} width={160} height={160} alt="Selected image preview" className="h-40 w-40 rounded-lg object-cover" />}<FormField label="Alternative text"><Input value={alt} onChange={event => setAlt(event.target.value)} maxLength={255} /></FormField><ErrorNotice error={uploadError} /><Button type="submit" disabled={pending || !file}>{pending ? "Uploading…" : "Upload image"}</Button></form><details className="rounded-lg border border-line p-3"><summary className="cursor-pointer text-sm font-medium">Add an existing image reference</summary><form onSubmit={save} className="mt-3 grid gap-3 sm:grid-cols-3"><FormField label="Image URL"><Input required value={url} onChange={e => setUrl(e.target.value)} /></FormField><FormField label="Storage key"><Input required value={key} onChange={e => setKey(e.target.value)} /></FormField><FormField label="Alt text"><Input value={alt} onChange={e => setAlt(e.target.value)} /></FormField><div className="sm:col-span-3"><ErrorNotice error={action.error} /><Button type="submit" disabled={action.pending}>Add image reference</Button></div></form></details></div>;
}

function ImageRow({ image, variantName }: { image: ImageRef; variantName: string }) {
  const [alt, setAlt] = useState(image.alt_text ?? ""); const [order, setOrder] = useState(String(image.sort_order)); const action = useAdminMutation();
  return <div className="space-y-2 rounded-lg border border-line p-3 text-sm"><Image unoptimized src={image.image_url} width={160} height={160} alt={image.alt_text ?? "Product image"} className="h-40 w-full rounded-lg object-cover" /><p className="font-medium">{variantName}</p><div className="flex flex-wrap items-end gap-2"><FormField label="Alt text"><Input value={alt} onChange={e => setAlt(e.target.value)} /></FormField><FormField label="Sort order"><Input type="number" min="0" value={order} onChange={e => setOrder(e.target.value)} /></FormField><Button variant="outline" onClick={() => void action.execute({ path: `/admin/images/${image.id}`, method: "PATCH", body: { alt_text: alt || null, sort_order: Number(order) } })}>Save image</Button><Button variant="outline" onClick={() => void action.execute({ path: `/admin/images/${image.id}`, method: "DELETE", confirm: "Remove this image reference?" })}>Remove</Button></div><ErrorNotice error={action.error} /></div>;
}
