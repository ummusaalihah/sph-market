import { MessagesSquare, BarChart3, Bell, Boxes, CreditCard, FileClock, LayoutDashboard, Package, PackageCheck, RotateCcw, Settings, ShoppingCart, SlidersHorizontal, Users, UsersRound } from "lucide-react";
import type { LucideIcon } from "lucide-react";

export type NavGroup = "Overview" | "Sales" | "Catalogue" | "Purchasing" | "Finance" | "Business" | "Administration";
export interface NavItem { label: string; href: string; permissions: string[]; icon: LucideIcon; group: NavGroup; ready?: boolean }
export const navigation: NavItem[] = [
  { label: "Dashboard", href: "/dashboard", permissions: ["dashboard.read"], icon: LayoutDashboard, group: "Overview", ready: true },
  { label: "Orders", href: "/orders", permissions: ["orders.read"], icon: ShoppingCart, group: "Sales", ready: true },
  { label: "Customers", href: "/customers", permissions: ["customers.read"], icon: UsersRound, group: "Sales", ready: true },
  { label: "Products and categories", href: "/products", permissions: ["products.read", "categories.manage"], icon: Package, group: "Catalogue", ready: true },
  { label: "Inventory", href: "/inventory", permissions: ["inventory.read"], icon: Boxes, group: "Catalogue", ready: true },
  { label: "Procurement", href: "/procurement", permissions: ["batches.read", "moq_campaigns.read"], icon: PackageCheck, group: "Purchasing", ready: true },
  { label: "FX and pricing", href: "/pricing", permissions: ["exchange_rates.read", "pricing.update", "offers.read"], icon: SlidersHorizontal, group: "Purchasing", ready: true },
  { label: "Payments", href: "/payments", permissions: ["payments.read"], icon: CreditCard, group: "Finance", ready: true },
  { label: "Refunds and rollovers", href: "/admin/refunds", permissions: ["refunds.read", "rollovers.read"], icon: RotateCcw, group: "Finance", ready: true },
  { label: "Reports", href: "/reports", permissions: ["reports.orders.read", "reports.procurement.read", "financial_reports.read"], icon: BarChart3, group: "Business", ready: true },
  { label: "Conversations", href: "/conversations", permissions: ["conversations.read"], icon: MessagesSquare, group: "Business", ready: true },
  { label: "Notifications", href: "/notifications", permissions: ["notifications.read"], icon: Bell, group: "Business", ready: true },
  { label: "Staff", href: "/staff", permissions: ["users.read"], icon: Users, group: "Administration", ready: true },
  { label: "Settings", href: "/settings", permissions: ["settings.read"], icon: Settings, group: "Administration", ready: true },
  { label: "Audit logs", href: "/audit-logs", permissions: ["audit_logs.read"], icon: FileClock, group: "Administration", ready: true },
];

export const navGroups: NavGroup[] = ["Overview", "Sales", "Catalogue", "Purchasing", "Finance", "Business", "Administration"];

export function visibleNavigation(permissions: string[]): NavItem[] {
  const allowed = new Set(permissions);
  return navigation.filter(item => item.permissions.some(permission => allowed.has(permission)));
}
