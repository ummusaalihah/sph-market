import { Suspense } from "react";
import { RefundsPage } from "@/features/admin/refunds";
export const metadata = { title: "Refunds and rollovers" };
export default function Page() {
  return (
    <Suspense fallback={<p role="status">Loading refunds…</p>}>
      <RefundsPage />
    </Suspense>
  );
}
