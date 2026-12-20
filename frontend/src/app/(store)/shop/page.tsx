import StorePage from "./store-page";
import { storeMetadata, publicApi } from "@/lib/store-metadata";
import type { Category } from "@/features/storefront/contracts";
export async function generateMetadata({ searchParams }: { searchParams: Promise<{ category?: string }> }) {
  const { category } = await searchParams;
  if (category && /^[a-z0-9-]+$/.test(category)) {
    try {
      const response = await fetch(publicApi + "/api/v1/categories", {
        next: { revalidate: 60 },
        signal: AbortSignal.timeout(3000),
      });
      if (response.ok) {
        const rows: Category[] = await response.json(),
          row = rows.find((c) => c.slug === category);
        if (row)
          return storeMetadata(
            "/shop?category=" + row.slug,
            row.seo_title || row.name + " | SPH Market",
            row.seo_description || row.description || "Explore " + row.name + " at SPH Market.",
            row.image_url ?? undefined,
          );
      }
    } catch {
      /* Keep catalogue recovery available while metadata is unavailable. */
    }
  }
  return storeMetadata(
    "/shop",
    "Shop Products | SPH Market",
    "Browse the SPH Market catalogue by category, availability and price. Compare purchasing options for each product.",
  );
}
export default StorePage;
