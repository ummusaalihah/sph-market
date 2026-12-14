import { CartProvider } from "@/features/storefront/cart-context";
import { StoreShell } from "@/features/storefront/ui";
export default function StoreLayout({ children }: { children: React.ReactNode }) { return <CartProvider><StoreShell>{children}</StoreShell></CartProvider>; }
