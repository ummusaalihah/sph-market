import { CategoryBrowser } from "@/features/storefront/discovery";
import { storeMetadata } from "@/lib/store-metadata";
export const metadata = {
  ...storeMetadata(
    "/categories",
    "Categories | SPH Market",
    "Explore SPH Market categories, shopping and pickup information.",
  ),
};
export default function Page() {
  return (
    <div className="mx-auto max-w-7xl px-5 py-9">
      <h1 className="mb-6 text-3xl font-black">Categories</h1>
      <CategoryBrowser />
    </div>
  );
}
