"use client";

import { useParams } from "next/navigation";
import { Suspense } from "react";
import { Card } from "@/components/ui/card";
import { useAuth } from "@/features/auth/auth-context";
import { navigation } from "@/features/navigation/items";
import { CataloguePage } from "@/features/admin/catalogue";
import { CustomersPage } from "@/features/admin/customers";
import { InventoryPage } from "@/features/admin/inventory";
import { OrdersPage } from "@/features/admin/orders";
import { PaymentsPage } from "@/features/admin/payments";
import { PricingPage } from "@/features/admin/pricing";
import { ProcurementPage } from "@/features/admin/procurement";
import { SettingsPage } from "@/features/admin/settings";
import { AuditPage } from "@/features/admin/audit";
import { RefundsPage } from "@/features/admin/refunds";
import { ReportsPage } from "@/features/admin/reports";
import { NotificationsPage } from "@/features/admin/notifications";
import { StaffPage } from "@/features/admin/staff";

export default function PendingPage() {
  const { section } = useParams<{ section: string }>();
  const { user } = useAuth();
  const item = navigation.find(entry => entry.href === `/${section}`);
  if (!item) return <Card><h2 className="text-xl font-bold">Page not found</h2></Card>;
  if (!item.permissions.some(permission => user?.permissions.includes(permission))) return <Card role="alert"><h2 className="text-xl font-bold">Access unavailable</h2><p className="mt-2 text-sm text-muted">Your account does not have permission for this area.</p></Card>;
  const pages: Record<string, React.ReactNode> = {
    products: <CataloguePage />,
    inventory: <InventoryPage />,
    procurement: <ProcurementPage />,
    pricing: <PricingPage />,
    customers: <CustomersPage />,
    orders: <OrdersPage />,
    payments: <PaymentsPage />,
    settings: <SettingsPage />,
    "audit-logs": <AuditPage />,
    refunds: <RefundsPage />,
    reports: <ReportsPage />,
    notifications: <NotificationsPage />,
    staff: <StaffPage />,
  };
  return pages[section] ? <Suspense fallback={<Card role="status">Loading…</Card>}>{pages[section]}</Suspense> : <Card><p className="text-xs font-bold uppercase tracking-wider text-brand">Coming later</p><h2 className="mt-3 text-2xl font-bold">{item.label}</h2><p className="mt-2 text-sm text-muted">This administrative area is pending implementation.</p></Card>;
}
