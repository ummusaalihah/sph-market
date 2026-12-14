import { LoginForm } from "@/features/auth/login-form";
import { AuthProvider } from "@/features/auth/auth-context";
export default function LoginPage() { return <AuthProvider><main className="grid min-h-screen place-items-center p-5"><LoginForm /></main></AuthProvider>; }
