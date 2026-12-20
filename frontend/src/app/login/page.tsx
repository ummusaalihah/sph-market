import {privateRobots} from "@/lib/store-metadata";
export const metadata={title:{absolute:"Staff Sign In | SPH Market Admin"},robots:privateRobots};
import { LoginForm } from "@/features/auth/login-form";
import { AuthProvider } from "@/features/auth/auth-context";
export default function LoginPage() { return <AuthProvider><main className="grid min-h-screen place-items-center p-5"><LoginForm /></main></AuthProvider>; }
