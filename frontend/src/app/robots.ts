import type { MetadataRoute } from "next";
import { storefront } from "@/lib/store-metadata";
export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*", allow: ["/$", "/shop$", "/shop/"], disallow: "/" },
    sitemap: new URL("/sitemap.xml", storefront).href,
  };
}
