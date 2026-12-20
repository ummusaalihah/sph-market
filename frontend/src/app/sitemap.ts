import type { MetadataRoute } from "next";
import { storefront, publicApi } from "@/lib/store-metadata";
import type { Page, Product } from "@/features/storefront/contracts";
export const dynamic = "force-dynamic";
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const links = ["/", "/shop","/categories","/faq"];
  let offset = 0;
  while (true) {
    const response = await fetch(publicApi + "/api/v1/products?limit=100&offset=" + offset, {
      cache: "no-store",
    });
    if (!response.ok) throw new Error("Public catalogue unavailable");
    const page: Page<Product> = await response.json();
    for (const item of page.items) links.push("/shop/" + encodeURIComponent(item.slug));
    offset += page.items.length;
    if (!page.items.length || offset >= page.total) break;
  }
  return links.map((path) => ({ url: new URL(path, storefront).href }));
}
