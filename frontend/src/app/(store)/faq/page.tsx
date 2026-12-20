import { Questions, CustomRequest } from "@/features/storefront/discovery";
import { storeMetadata } from "@/lib/store-metadata";
export const metadata = {
  ...storeMetadata(
    "/faq",
    "Help & FAQ | SPH Market",
    "Explore SPH Market help & faq, shopping and pickup information.",
  ),
};
export default function Page() {
  return (
    <div className="mx-auto max-w-3xl px-5 py-9">
      <h1 className="mb-6 text-3xl font-black">Help & FAQ</h1>
      <Questions />
      <CustomRequest />
    </div>
  );
}
