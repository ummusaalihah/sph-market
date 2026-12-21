import { notFound } from "next/navigation";
import { AuthGuard } from "@/features/auth/auth-guard";
import { AuthProvider } from "@/features/auth/auth-context";
import { Conversations } from "@/features/admin/conversations";

export default function Simulator() {
  if (process.env.NODE_ENV === "production" || process.env.NEXT_PUBLIC_WHATSAPP_SIMULATOR !== "true")
    notFound();
  return (
    <AuthProvider>
      <AuthGuard>
        <main className="mx-auto max-w-screen-2xl p-3 md:p-8">
          <Conversations simulator />
        </main>
      </AuthGuard>
    </AuthProvider>
  );
}
