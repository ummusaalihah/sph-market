import { PolicyText } from "@/features/storefront/discovery";
import { storeMetadata } from "@/lib/store-metadata";
export const metadata = {
  ...storeMetadata(
    "/terms",
    "Terms and Conditions | SPH Market",
    "Explore SPH Market terms and conditions, shopping and pickup information.",
  ),
  robots: { index: false, follow: true },
};
export default function Page() {
  return (
    <div className="mx-auto max-w-3xl px-5 py-9">
      <h1 className="mb-6 text-3xl font-black">Terms and Conditions</h1>
      <PolicyText name="terms" />
    </div>
  );
}
