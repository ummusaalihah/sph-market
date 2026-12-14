"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { LogOut, Menu, X } from "lucide-react";
import { useState } from "react";
import { useAuth } from "@/features/auth/auth-context";
import { navigation, visibleNavigation } from "@/features/navigation/items";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function AdminShell({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [logoutError, setLogoutError] = useState<string | null>(null);
  const items = visibleNavigation(user?.permissions ?? []);
  const current = navigation.find(item => item.href === pathname);

  const links = <nav aria-label="Admin navigation" className="space-y-1 px-3 py-5">{items.map(item => {
    const Icon = item.icon;
    return <Link key={item.href} href={item.href} onClick={() => setOpen(false)} aria-current={pathname === item.href ? "page" : undefined} className={cn("flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium text-slate-600 hover:bg-slate-100", pathname === item.href && "bg-blue-50 text-brand") }><Icon size={18} aria-hidden="true" /><span className="flex-1">{item.label}</span>{!item.ready && <span className="text-[10px] font-bold uppercase tracking-wide text-muted">Soon</span>}</Link>;
  })}</nav>;

  return <div className="min-h-screen lg:grid lg:grid-cols-[260px_1fr]">
    <aside className="hidden min-h-screen border-r border-line bg-surface lg:block"><div className="border-b border-line px-6 py-6"><p className="text-xs font-bold uppercase tracking-[0.2em] text-brand">SMH Market</p><p className="mt-1 text-lg font-bold">Admin</p></div>{links}</aside>
    {open && <div className="fixed inset-0 z-40 lg:hidden"><button type="button" aria-label="Close navigation" className="absolute inset-0 bg-slate-950/40" onClick={() => setOpen(false)} /><aside className="relative h-full w-[min(85vw,300px)] overflow-y-auto bg-surface shadow-xl"><div className="flex items-center justify-between border-b border-line px-5 py-5"><strong>SMH Market Admin</strong><Button variant="ghost" aria-label="Close menu" onClick={() => setOpen(false)}><X size={20} /></Button></div>{links}</aside></div>}
    <div className="min-w-0"><header className="flex min-h-20 items-center justify-between gap-4 border-b border-line bg-surface px-4 sm:px-8"><div className="flex min-w-0 items-center gap-3"><Button variant="ghost" className="lg:hidden" aria-label="Open menu" aria-expanded={open} onClick={() => setOpen(true)}><Menu size={22} /></Button><div><p className="text-xs text-muted">Admin / {current?.label ?? (pathname === "/account" ? "My account" : "Workspace")}</p><h1 className="truncate text-lg font-semibold">{current?.label ?? (pathname === "/account" ? "My account" : "Workspace")}</h1></div></div><details className="relative"><summary className="cursor-pointer list-none rounded-lg px-3 py-2 text-right hover:bg-canvas"><span className="block text-sm font-semibold">{user?.full_name}</span><span className="block text-xs capitalize text-muted">{user?.role}</span></summary><div className="absolute right-0 z-20 mt-2 w-52 rounded-xl border border-line bg-surface p-2 shadow-lg"><p className="truncate px-3 py-2 text-xs text-muted">{user?.email}</p><Link href="/account" className="block rounded-lg px-3 py-2 text-sm hover:bg-canvas">My account</Link><Button variant="ghost" className="w-full justify-start" onClick={() => { void logout().catch(() => setLogoutError("Server logout failed. Your local session is cleared.")); }}><LogOut size={16} /> Log out</Button></div></details></header>{logoutError && <p role="alert" className="bg-red-50 px-8 py-3 text-sm text-red-800">{logoutError}</p>}<main className="mx-auto max-w-7xl p-4 sm:p-8">{children}</main></div>
  </div>;
}
