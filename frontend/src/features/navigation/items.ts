import { BarChart3, Bell, Boxes, CreditCard, FileClock, LayoutDashboard, Package, PackageCheck, RotateCcw, Settings, ShoppingCart, SlidersHorizontal, Users, UsersRound } from "lucide-react";
import type { LucideIcon } from "lucide-react";

export interface NavItem { label: string; href: string; permissions: string[]; icon: LucideIcon; ready?: boolean }
export const navigation: NavItem[] = [
  { label: "Dashboard", href: "/dashboard", permissions: ["dashboard.read"], icon: LayoutDashboard, ready: true },
  { label: "Orders", href: "/orders", permissions: ["orders.read"], icon: ShoppingCart, ready: true },
  { label: "Products and categories", href: "/products", permissions: ["products.read", "categories.manage"], icon: Package, ready: true },
  { label: "Inventory", href: "/inventory", permissions: ["inventory.read"], icon: Boxes, ready: true },
  { label: "Procurement", href: "/procurement", permissions: ["batches.read", "moq_campaigns.read"], icon: PackageCheck, ready: true },
  { label: "FX and pricing", href: "/pricing", permissions: ["exchange_rates.read", "pricing.update", "offers.read"], icon: SlidersHorizontal, ready: true },
  { label: "Payments", href: "/payments", permissions: ["payments.read"], icon: CreditCard, ready: true },
  { label: "Customers", href: "/customers", permissions: ["customers.read"], icon: UsersRound, ready: true },
  { label: "Refunds and rollovers", href: "/refunds", permissions: ["refunds.read", "rollovers.read"], icon: RotateCcw, ready: true },
  { label: "Reports", href: "/reports", permissions: ["reports.orders.read", "reports.procurement.read", "financial_reports.read"], icon: BarChart3, ready: true },
  { label: "Notifications", href: "/notifications", permissions: ["notifications.read"], icon: Bell, ready: true },
  { label: "Staff", href: "/staff", permissions: ["users.read"], icon: Users, ready: true },
  { label: "Settings", href: "/settings", permissions: ["settings.read"], icon: Settings, ready: true },
  { label: "Audit logs", href: "/audit-logs", permissions: ["audit_logs.read"], icon: FileClock, ready: true },
];

export function visibleNavigation(permissions: string[]): NavItem[] {
  const allowed = new Set(permissions);
  return navigation.filter(item => item.permissions.some(permission => allowed.has(permission)));
}
