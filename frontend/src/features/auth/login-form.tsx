"use client";
import {PasswordInput} from "@/components/ui/password-input";

import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ErrorNotice } from "@/features/admin/shared";
import { ApiError } from "@/lib/api/client";
import { loginDestination } from "./destination";
import { useAuth } from "./auth-context";

const schema = z.object({ identifier: z.string().trim().min(1, "Enter your username or email."), password: z.string().min(1, "Enter your password.") });
type Values = z.infer<typeof schema>;

export function LoginForm() {
  const { login, status,retry,user } = useAuth();
  const router = useRouter();
  useEffect(() => { if (status === "authenticated") router.replace(loginDestination(location.search,user?.permissions)); }, [status, router,user]);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Values>({ resolver: zodResolver(schema) });
  const [error, setError] = useState<string | null>(null);
  if (status === "loading" || status === "authenticated") return <p role="status" className="text-muted">Checking your session…</p>;
  return <Card className="w-full max-w-md p-8">
    <div className="mb-8"><p className="text-sm font-bold uppercase tracking-[0.2em] text-brand">SPH Market</p><h1 className="mt-3 text-3xl font-bold">Staff sign in</h1><p className="mt-2 text-sm text-muted">Enter your staff credentials to open the admin workspace.</p></div>
    {status === "error" && <p role="alert" className="mb-5 rounded-lg bg-red-50 p-3 text-sm text-red-800">Session restoration is unavailable. You can still sign in. <Button type="button" onClick={retry}>Retry session</Button></p>}
    <form onSubmit={handleSubmit(async values => { setError(null); try { await login(values.identifier, values.password); } catch (failure) { setError(failure instanceof ApiError ? `${failure.message}${failure.requestId ? ` (request ${failure.requestId})` : ""}` : "Sign in is unavailable. Please try again."); } })} className="space-y-5">
      <div><label htmlFor="identifier" className="mb-2 block text-sm font-medium">Username or email</label><Input id="identifier" autoComplete="username" aria-invalid={!!errors.identifier} {...register("identifier")} />{errors.identifier && <p className="mt-1 text-sm text-red-700">{errors.identifier.message}</p>}</div>
      <div><label htmlFor="password" className="mb-2 block text-sm font-medium">Password</label><PasswordInput id="password" autoComplete="current-password" aria-invalid={!!errors.password} {...register("password")} />{errors.password && <p className="mt-1 text-sm text-red-700">{errors.password.message}</p>}</div>
      <ErrorNotice error={error}/>
      <Button type="submit" className="w-full" disabled={isSubmitting}>{isSubmitting ? "Signing in…" : "Sign in"}</Button>
    </form>
  </Card>;
}
