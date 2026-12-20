"use client";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { ArrowLeft, ArrowRight, CheckCircle, Circle, AlertTriangle, XCircle, Package } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { productSchema, suggestSlug } from "./contracts";
import {
  ErrorNotice,
  FormField,
  QueryPanel,
  Status,
  useAdminMutation,
  useAllowed,
  useResource,
} from "./shared";
import { selectStyle, type Product, type Category, type Readiness } from "./product-types";
import { Field, useUnsaved } from "./product-fields";
import { VariantsStep } from "./product-variants";
import { OffersStep } from "./product-offers";
import { PricingStep, ReviewStep } from "./product-pricing";

const steps = [
  "Basic information",
  "Variants and images",
  "Purchase options",
  "Pricing",
  "Review and publish",
];
const hashes = ["basic", "variants", "offers", "pricing", "review"];
export function ProductWorkflow({ id }: { id?: string }) {
  const router = useRouter(),
    [step, setStep] = useState(0),
    [visited, setVisited] = useState<number[]>([]),
    [changed, setChanged] = useState<number[]>([]);
  const canCreate = useAllowed("products.create"),
    canRead = useAllowed("products.read"),
    canPublish = useAllowed("products.publish"),
    canManage = useAllowed("categories.manage"),
    canEdit = useAllowed("products.update");
  const product = useResource<Product>(["product", id], id && canRead ? "/admin/products/" + id : null);
  const check = useResource<Readiness>(
    ["product-readiness", id],
    id && canRead ? "/admin/products/" + id + "/readiness" : null,
  );
  const categories = useResource<Category[]>(
    [canManage ? "categories" : "public-categories"],
    canManage ? "/admin/categories" : "/categories",
  );
  const current = product.data,
    readiness = check.data;
  const done = [
    !!current,
    !!current?.variants.some((v) => v.is_active),
    !!readiness?.offer_count,
    !!readiness?.priced_count,
    !!readiness?.ready,
  ];
  const dirty = (index: number, value: boolean) =>
    setChanged((old) => (value ? [...new Set([...old, index])] : old.filter((i) => i !== index)));
  useUnsaved(changed.length > 0);
  function go(index: number) {
    setStep(index);
    setVisited((old) => [...new Set([...old, index])]);
    if (id) {
      history.replaceState(history.state, "", "#" + hashes[index]);
      sessionStorage.setItem("product-step:" + id, hashes[index]);
    }
  }
  useEffect(() => {
    if (id) {
      const index = hashes.indexOf(
        location.hash.slice(1) || sessionStorage.getItem("product-step:" + id) || "basic",
      );
      setStep(Math.max(index, 0));
      setVisited([Math.max(index, 0)]);
    }
  }, [id]);
  useEffect(() => {
    if (id) document.title = "Edit Product – " + steps[step] + " | SPH Market Admin";
  }, [id, step]);
  if (!canRead || (!id && !canCreate))
    return <Card role="alert">Product setup is unavailable for this account.</Card>;
  const basic = (
    <BasicStep
      key={id ?? "new"}
      product={current}
      disabled={!!id && !canEdit}
      categories={categories.data ?? []}
      canCreateCategory={canManage}
      dirty={(value) => dirty(0, value)}
      onSaved={(saved, next) => {
        dirty(0, false);
        if (!id) router.replace("/products/" + saved.id + "/edit#" + (next ? "variants" : "basic"));
        else if (next) go(1);
      }}
    />
  );
  const fix = !done[1] ? 1 : !done[2] ? 2 : !done[3] ? 3 : 2;
  return (
    <div className="mx-auto max-w-7xl space-y-5">
      <Link href="/products" className="inline-flex items-center gap-2 text-sm font-semibold text-brand">
        <ArrowLeft size={16} /> Products
      </Link>
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">{current?.name ?? (id ? "Edit product" : "Create a product")}</h1>
        <Status
          value={
            current?.is_active
              ? "Published"
              : changed.length
                ? "Unsaved changes"
                : id
                  ? "Draft"
                  : "New product"
          }
        />
      </header>
      <nav aria-label="Product setup steps" className="overflow-x-auto">
        <ol className="flex min-w-[680px] gap-2">
          {steps.map((label, index) => (
            <li key={label} className="flex-1">
              <button
                type="button"
                disabled={!id && index > 0}
                onClick={() => go(index)}
                aria-current={step === index ? "step" : undefined}
                className={
                  "flex min-h-16 w-full items-center gap-2 rounded-xl border px-3 text-left text-xs font-semibold disabled:opacity-50 " +
                  (step === index ? "border-brand bg-blue-50 text-brand" : "border-line bg-white text-muted")
                }
              >
                {changed.includes(index) ? (
                  <AlertTriangle aria-label="Unsaved changes" size={17} className="shrink-0 text-amber-700" />
                ) : done[index] ? (
                  <CheckCircle aria-label="Completed" size={17} className="shrink-0 text-green-700" />
                ) : (
                  <span aria-label={!id && index ? "Unavailable" : "Incomplete"}>{index + 1}</span>
                )}
                {label}
              </button>
            </li>
          ))}
        </ol>
      </nav>
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_270px]">
        <div className="min-w-0 space-y-5">
          {categories.isError && (
            <Button variant="outline" onClick={() => void categories.refetch()}>
              Retry loading categories
            </Button>
          )}
          {!id ? (
            basic
          ) : (
            <QueryPanel query={product}>
              {(item) => (
                <>
                  <div hidden={step !== 0}>{basic}</div>
                  {visited.includes(1) && (
                    <div hidden={step !== 1}>
                      <VariantsStep product={item} dirty={(value) => dirty(1, value)} />
                    </div>
                  )}
                  {visited.includes(2) && (
                    <div hidden={step !== 2}>
                      <OffersStep product={item} dirty={(value) => dirty(2, value)} />
                    </div>
                  )}
                  {visited.includes(3) && (
                    <div hidden={step !== 3}>
                      <PricingStep product={item} dirty={(value) => dirty(3, value)} />
                    </div>
                  )}
                  {step === 4 && (
                    <ReviewStep
                      product={item}
                      category={categories.data?.find((c) => c.id === item.category_id)?.name}
                      readiness={readiness}
                      canPublish={canPublish}
                      go={go}
                      dirty={changed.length > 0}
                    />
                  )}
                </>
              )}
            </QueryPanel>
          )}
          <div className="flex flex-wrap justify-between gap-2 border-t border-line pt-4">
            {step > 0 && (
              <Button variant="outline" onClick={() => go(step - 1)}>
                <ArrowLeft size={16} />
                Back
              </Button>
            )}
            <Button asChild variant="outline">
              <Link href="/products">
                {!id ? "Cancel" : current?.is_active ? "Close editor" : "Close draft"}
              </Link>
            </Button>
            {step > 0 && step < 4 && (
              <Button onClick={() => go(step + 1)}>
                {step === 3 ? "Review" : "Continue"}
                <ArrowRight size={16} />
              </Button>
            )}
          </div>
        </div>
        <aside className="h-fit space-y-4 lg:sticky lg:top-24">
          <Card className="space-y-3">
            {current?.images[0] ? (
              <Image
                unoptimized
                src={current.images[0].image_url}
                alt={current.images[0].alt_text || current.name}
                width={280}
                height={280}
                className="aspect-square w-full rounded-lg object-cover"
              />
            ) : (
              <Package size={40} className="text-muted" />
            )}
            <p className="font-bold">{current?.name || "Product preview"}</p>
            <p className="line-clamp-4 whitespace-pre-wrap text-sm text-muted">{current?.description}</p>
          </Card>
          <Card>
            <h2 className="text-sm font-bold">Publication readiness · {done.filter(Boolean).length}/5</h2>
            {check.isError && (
              <Button variant="outline" onClick={() => void check.refetch()}>
                Retry readiness check
              </Button>
            )}
            <ul className="my-3 space-y-3 text-xs">
              {[
                "Product information saved",
                "Active variant",
                "Purchase options configured",
                readiness?.pending_count && !done[3] ? "Pricing awaiting approval" : "Approved price",
                "Eligible for publication",
              ].map((label, i) => (
                <li key={label} className="flex items-center gap-2">
                  {done[i] ? (
                    <CheckCircle size={16} aria-label="Completed" className="text-green-700" />
                  ) : i === 4 && readiness ? (
                    <XCircle size={16} aria-label="Blocked" className="text-red-700" />
                  ) : i === 3 && readiness?.pending_count ? (
                    <AlertTriangle aria-label="Requires attention" size={16} className="text-amber-700" />
                  ) : (
                    <Circle size={16} aria-label="Incomplete" className="text-muted" />
                  )}
                  {label}
                  {!done[i] && id && (
                    <button
                      className="ml-auto font-semibold text-brand underline"
                      onClick={() => go(i === 4 ? fix : i)}
                    >
                      Fix
                    </button>
                  )}
                </li>
              ))}
            </ul>
            {readiness?.issues.map((issue) => (
              <p key={issue} className="mb-2 text-xs text-red-700">
                {issue}{" "}
                <button className="underline" onClick={() => go(issue.includes("Category") ? 0 : fix)}>
                  Fix
                </button>
              </p>
            ))}
            {!current?.images.length && (
              <p className="text-xs text-muted">Images are recommended and optional.</p>
            )}
          </Card>
        </aside>
      </div>
    </div>
  );
}

function BasicStep({
  product,
  categories,
  disabled,
  canCreateCategory,
  dirty,
  onSaved,
}: {
  product?: Product;
  categories: Category[];
  disabled: boolean;
  canCreateCategory: boolean;
  dirty: (value: boolean) => void;
  onSaved: (p: Product, next: boolean) => void;
}) {
  const [name, setName] = useState(product?.name ?? ""),
    [slug, setSlug] = useState(product?.slug ?? ""),
    [manual, setManual] = useState(!!product),
    [category, setCategory] = useState(product?.category_id ?? ""),
    [description, setDescription] = useState(product?.description ?? ""),
    [newCategory, setNewCategory] = useState(""),
    [origin, setOrigin] = useState(""),
    [status, setStatus] = useState(""),
    action = useAdminMutation(),
    create = useAdminMutation();
  useEffect(() => setOrigin(process.env.NEXT_PUBLIC_STOREFRONT_URL || location.origin), []);
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "next";
    const parsed = productSchema.safeParse({ name, slug, category_id: category, description });
    if (!parsed.success) {
      setStatus("Check the product name and URL.");
      return;
    }
    const saved = await action.execute<Product>({
      path: product ? "/admin/products/" + product.id : "/admin/products",
      method: product ? "PATCH" : "POST",
      body: { ...parsed.data, category_id: category || null, description: description || null },
    });
    if (saved) {
      setStatus(product?.is_active ? "Changes saved" : "Draft saved");
      onSaved(saved, next);
    }
  }
  return (
    <Card className="space-y-4">
      <h2 className="text-xl font-bold">Basic information</h2>
      <form onSubmit={save}>
        <fieldset
          className="space-y-4"
          disabled={disabled || action.pending || create.pending}
          onChange={() => {
            dirty(true);
            setStatus("Unsaved changes");
            action.clearError();
          }}
        >
          <Field
            label="Product name (required)"
            name="name"
            errors={action.fields}
            required
            maxLength={200}
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              if (!manual) setSlug(suggestSlug(e.target.value));
            }}
          />
          <FormField label="Category (optional)">
            <select className={selectStyle} value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">No category</option>
              {category && !categories.some((c) => c.id === category) && (
                <option value={category}>Current category</option>
              )}
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                  {c.is_active === false ? " (inactive)" : ""}
                </option>
              ))}
            </select>
          </FormField>
          {canCreateCategory && (
            <details>
              <summary className="cursor-pointer text-sm font-semibold text-brand">Create a category</summary>
              <div className="mt-2 flex gap-2">
                <Input
                  aria-label="New category name"
                  placeholder="Category name"
                  maxLength={100}
                  value={newCategory}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") e.preventDefault();
                  }}
                  onChange={(e) => setNewCategory(e.target.value)}
                />
                <Button
                  type="button"
                  variant="outline"
                  disabled={!suggestSlug(newCategory) || create.pending}
                  onClick={async () => {
                    const c = await create.execute<Category>({
                      path: "/admin/categories",
                      method: "POST",
                      body: { name: newCategory.trim(), slug: suggestSlug(newCategory) },
                    });
                    if (c) {
                      setCategory(c.id);
                      setNewCategory("");
                    }
                  }}
                >
                  {create.pending ? "Adding…" : "Add"}
                </Button>
              </div>
              <ErrorNotice error={create.error} />
            </details>
          )}
          <Field
            label="Product URL (required)"
            name="slug"
            errors={action.fields}
            required
            maxLength={250}
            pattern="[a-z0-9]+(-[a-z0-9]+)*"
            value={slug}
            onChange={(e) => {
              setManual(true);
              setSlug(e.target.value);
            }}
          />
          <p className="break-all text-sm text-muted">
            {origin.replace(/\/$/, "")}/shop/{slug}
          </p>
          {product?.is_active && slug !== product.slug && (
            <p className="text-sm text-amber-700">
              Changing this published address can break existing links.
            </p>
          )}
          <FormField label="Description (optional)">
            <textarea
              className="min-h-36 w-full rounded-lg border border-line p-3"
              placeholder={
                "Describe the product, then list key features on separate lines.\n• Capacity\n• Materials and care"
              }
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </FormField>
          <p role="status" className="text-sm">
            {action.pending ? "Saving…" : action.error ? "Save failed" : status}
          </p>
          <ErrorNotice error={action.error} />
          {!disabled && (
            <div className="flex flex-wrap gap-2">
              {product && status === "Unsaved changes" && (
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => {
                    setName(product.name);
                    setSlug(product.slug);
                    setCategory(product.category_id ?? "");
                    setDescription(product.description ?? "");
                    setNewCategory("");
                    dirty(false);
                    setStatus("");
                    action.clearError();
                  }}
                >
                  Discard edits
                </Button>
              )}
              <Button type="submit" variant="outline">
                {product?.is_active ? "Save changes" : "Save draft"}
              </Button>
              <Button type="submit" value="next">
                Save and continue
              </Button>
            </div>
          )}
        </fieldset>
      </form>
    </Card>
  );
}
