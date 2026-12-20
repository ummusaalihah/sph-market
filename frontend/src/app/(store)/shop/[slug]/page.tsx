import { cache } from "react";
import { notFound } from "next/navigation";
import StorePage from "./store-page";
import { privateRobots, productMetadata, publicApi } from "@/lib/store-metadata";
import type { ProductDetail } from "@/features/storefront/contracts";
type Props = { params: Promise<{ slug: string }> };
const load = cache(async (slug: string) => {
  if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(slug)) notFound();
  const result = await fetch(publicApi + "/api/v1/products/" + encodeURIComponent(slug), {
    cache: "no-store",
    signal: AbortSignal.timeout(6000),
  }).catch(() => null);
  if (result?.status === 404) notFound();
  if (!result?.ok) return null;
  const product: ProductDetail = await result.json();
  return product.slug === slug ? productMetadata(product) : null;
});
export async function generateMetadata({ params }: Props) {
  return (await load((await params).slug))?.metadata ?? { title: "Product", robots: privateRobots };
}
export default async function ProductPage({ params }: Props) {
  const info = await load((await params).slug);
  return (
    <>
      {info && (
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(info.structured).replace(/</g, "\\u003c") }}
        />
      )}
      <StorePage />
    </>
  );
}
