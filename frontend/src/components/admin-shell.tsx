"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ChevronDown, ChevronLeft, ChevronRight, LogOut, Menu, X } from "lucide-react";
import { useState } from "react";
import { useAuth } from "@/features/auth/auth-context";
import { navGroups, navigation, visibleNavigation, type NavGroup } from "@/features/navigation/items";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function AdminShell({ children }: { children: React.ReactNode }) {
  const { user, logout } = useAuth();
  const route = usePathname();
  const pathname=route==="/admin/refunds"?route:route.replace(/^\/admin\//,"/");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [closedGroups, setClosedGroups] = useState<NavGroup[]>([]);
  const [logoutError, setLogoutError] = useState<string | null>(null);
  const items = visibleNavigation(user?.permissions ?? []);
  const current = navigation.find(item => pathname === item.href || pathname.startsWith(item.href + "/"));
  const pageName = pathname === "/account" ? "My account" : current?.label ?? "Workspace";

  function toggleGroup(group: NavGroup) {
    setClosedGroups(previous => previous.includes(group) ? previous.filter(item => item !== group) : [...previous, group]);
  }

  const links = <nav aria-label="Admin navigation" className="space-y-4 px-3 py-4">{navGroups.map(group => {
    const entries = items.filter(item => item.group === group);
    if (!entries.length) return null;
    const isClosed = closedGroups.includes(group);
    return <div key={group}><button type="button" aria-expanded={!isClosed} aria-label={group + " navigation"} onClick={() => toggleGroup(group)} className={cn("flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-[11px] font-bold uppercase tracking-wider text-muted hover:bg-canvas", collapsed && "lg:justify-center")}><span className={cn(collapsed && "lg:sr-only")}>{group}</span><ChevronDown size={14} className={cn("transition-transform", isClosed && "-rotate-90", collapsed && "lg:hidden")} /></button>{!isClosed && <div className="space-y-1">{entries.map(item => {
      const Icon = item.icon;
      const active = pathname === item.href || pathname.startsWith(item.href + "/");
      return <Link key={item.href} href={item.href.startsWith("/admin/")?item.href:"/admin"+item.href} title={item.label} onClick={() => setMobileOpen(false)} aria-current={active ? "page" : undefined} className={cn("flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium text-slate-600 hover:bg-slate-100", active && "bg-blue-50 text-brand", collapsed && "lg:justify-center")}><Icon size={18} aria-hidden="true" className="shrink-0" /><span className={cn("flex-1", collapsed && "lg:sr-only")}>{item.label}</span></Link>;
    })}</div>}</div>;
  })}</nav>;

  return <div className={cn("min-h-screen lg:grid", collapsed ? "lg:grid-cols-[76px_minmax(0,1fr)]" : "lg:grid-cols-[260px_minmax(0,1fr)]")}>
    <aside className="sticky top-0 hidden h-screen overflow-y-auto border-r border-line bg-surface lg:block"><div className={cn("flex items-center justify-between border-b border-line px-4 py-5", collapsed && "flex-col gap-2")}><div className={cn(collapsed && "sr-only")}><p className="text-xs font-bold uppercase tracking-[0.2em] text-brand">SPH Market</p><p className="mt-1 text-lg font-bold">Admin</p></div><Button variant="ghost" className="h-9 w-9 p-0" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={() => setCollapsed(value => !value)}>{collapsed ? <ChevronRight size={18} /> : <ChevronLeft size={18} />}</Button></div>{links}</aside>
    {mobileOpen && <div className="fixed inset-0 z-40 lg:hidden"><button type="button" aria-label="Close navigation" className="absolute inset-0 bg-slate-950/40" onClick={() => setMobileOpen(false)} /><aside className="relative h-full w-[min(85vw,320px)] overflow-y-auto bg-surface shadow-xl"><div className="flex items-center justify-between border-b border-line px-5 py-5"><strong>SPH Market Admin</strong><Button variant="ghost" aria-label="Close menu" onClick={() => setMobileOpen(false)}><X size={20} /></Button></div>{links}</aside></div>}
    <div className="min-w-0"><header className="flex min-h-20 items-center justify-between gap-4 border-b border-line bg-surface px-4 sm:px-8"><div className="flex min-w-0 items-center gap-3"><Button variant="ghost" className="lg:hidden" aria-label="Open menu" aria-expanded={mobileOpen} onClick={() => setMobileOpen(true)}><Menu size={22} /></Button><div className="min-w-0"><nav aria-label="Breadcrumb" className="truncate text-sm text-muted"><Link href="/admin" className="hover:underline">Admin</Link>{current && current.group !== "Overview" ? " / " + current.group : ""}<span className="font-semibold text-ink"> / {pageName}</span></nav></div></div><details className="relative"><summary className="cursor-pointer list-none rounded-lg px-3 py-2 text-right hover:bg-canvas"><span className="block text-sm font-semibold">{user?.full_name}</span><span className="block text-xs capitalize text-muted">{user?.role}</span></summary><div className="absolute right-0 z-20 mt-2 w-52 rounded-xl border border-line bg-surface p-2 shadow-lg"><p className="truncate px-3 py-2 text-xs text-muted">{user?.email}</p><Link href="/admin/account" className="block rounded-lg px-3 py-2 text-sm hover:bg-canvas">My account</Link><Button variant="ghost" className="w-full justify-start" onClick={() => { void logout().catch(() => setLogoutError("Server logout failed. Your local session is cleared.")); }}><LogOut size={16} /> Log out</Button></div></details></header>{logoutError && <p role="alert" className="bg-red-50 px-8 py-3 text-sm text-red-800">{logoutError}</p>}<main className="w-full p-4 sm:p-8">{children}</main></div>
  </div>;
}
