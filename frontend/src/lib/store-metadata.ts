import type { Metadata } from "next";
import type { ProductDetail } from "@/features/storefront/contracts";

export const storefront = new URL(process.env.NEXT_PUBLIC_STOREFRONT_URL || "https://www.sphmarket.com");
export const publicApi = process.env.API_ORIGIN || "http://127.0.0.1:8000";
export const privateRobots = { index: false, follow: false };
export function storeMetadata(path: string, title: string, description: string, image?: string): Metadata {
  const url = new URL(path, storefront).href;
  const images = image ? [image] : [];
  return {
    title: { absolute: title },
    description,
    alternates: { canonical: url },
    openGraph: { type: "website", siteName: "SPH Market", title, description, url, images },
    twitter: { card: image ? "summary_large_image" : "summary", title, description, images },
  };
}
export function productMetadata(product: ProductDetail) {
  const cover = [...product.images].sort((a, b) => a.sort_order - b.sort_order)[0]?.image_url;
  let image: string | undefined;
  if (cover && URL.canParse(cover)) {
    const url = new URL(cover);
    if (
      url.protocol === "https:" &&
      !url.search &&
      !url.hash &&
      !url.username &&
      !url.password &&
      !url.hostname.endsWith(".r2.cloudflarestorage.com")
    )
      image = url.href;
  }
  const path = "/shop/" + encodeURIComponent(product.slug),
    description =
      product.description?.trim().replace(/\s+/g, " ").slice(0, 180) ||
      "Explore " + product.name + " and available purchase options at SPH Market.";
  return {
    metadata: storeMetadata(path, product.name + " | SPH Market", description, image),
    structured: {
      "@context": "https://schema.org",
      "@type": "Product",
      name: product.name,
      description,
      url: new URL(path, storefront).href,
      image,
      offers: product.offers.map((o) => ({
        "@type": "Offer",
        priceCurrency: "NGN",
        price: o.selling_price,
        availability:
          o.purchase_type === "in_stock" ? "https://schema.org/InStock" : "https://schema.org/PreOrder",
        url: new URL(path, storefront).href,
      })),
    },
  };
}
