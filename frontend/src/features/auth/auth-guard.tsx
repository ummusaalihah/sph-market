"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { useAuth } from "./auth-context";

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const { status, error, retry } = useAuth();
  const router = useRouter();
  useEffect(() => { if (status === "anonymous") router.replace("/login?returnTo="+encodeURIComponent(location.pathname+location.search+location.hash)); }, [status, router]);
  if (status === "loading" || status === "anonymous") return <div className="grid min-h-screen place-items-center text-muted" role="status">Checking your session…</div>;
  if (status === "error") return <div className="grid min-h-screen place-items-center p-6"><div role="alert" className="space-y-4 text-center"><p>{error}</p><Button onClick={retry}>Try again</Button></div></div>;
  return children;
}
