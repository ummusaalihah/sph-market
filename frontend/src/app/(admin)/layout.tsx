import { AuthGuard } from "@/features/auth/auth-guard";
import { AdminShell } from "@/components/admin-shell";
import { AuthProvider } from "@/features/auth/auth-context";
export default function AdminLayout({ children }: { children: React.ReactNode }) { return <AuthProvider><AuthGuard><AdminShell>{children}</AdminShell></AuthGuard></AuthProvider>; }
