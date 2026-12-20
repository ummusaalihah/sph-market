// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { render, cleanup, screen, fireEvent } from "@testing-library/react";
import Home from "@/app/(store)/store-page";
import { QueryClientProvider, QueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api/client";
import { PasswordInput } from "@/components/ui/password-input";
import { loginDestination } from "@/features/auth/destination";
import { converted } from "@/features/admin/currency";
import { Add, eligible, minimum, selection } from "./shopping";
import { CartProvider } from "./cart-context";
import { estimatedCartTotal, type ProductDetail } from "./contracts";
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  sessionStorage.clear();
  vi.restoreAllMocks();
});
const stock: ProductDetail = {
  id: "t",
  name: "Tote",
  slug: "tote",
  description: null,
  category_id: null,
  images: [],
  variants: [{ id: "v", name: "Default", attributes: {}, sku: "T" }],
  offers: [
    {
      id: "a",
      variant_id: "v",
      purchase_type: "in_stock",
      selling_price: "4200.00",
      shipping_fee: "0.00",
      batch_id: null,
      moq_campaign_id: null,
      min_order_quantity: 1,
      group_key: "in_stock",
    },
  ],
};
it("adds implicit stock directly and announces the action", () => {
  vi.stubGlobal("localStorage", sessionStorage);
  render(
    <CartProvider>
      <Add p={stock} offers={stock.offers} />
    </CartProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: /Add to cart · Tote/ }));
  expect(screen.getByRole("status").textContent).toContain("Added to cart");
  expect(JSON.parse(localStorage.getItem("sph-cart-v1")!)[0].offerId).toBe("a");
});
it("keeps charges and rounded minimums in kobo", () => {
  const preorder = {
    ...stock.offers[0],
    purchase_type: "preorder" as const,
    id: "b",
    selling_price: "10000.00",
    shipping_fee: "1000.00",
    closes_at: "2020-01-01T00:00:00Z",
  };
  expect(estimatedCartTotal([selection(stock, stock.offers[0], 1), selection(stock, preorder, 2)])).toBe(
    "26200.00",
  );
  expect(eligible(preorder, Date.now())).toBe(false);
  expect(minimum(101, "50.00")).toBe(51);
  expect(converted("12.55", "1500.01000000")).toBe("18825.13");
});
it("protects staff return destinations", () => {
  for (const url of ["//example.org", "/login", "/products", "/admin", "/orders/../login"])
    expect(loginDestination("?returnTo=" + encodeURIComponent(url), ["orders.read"])).toBe("/orders");
  expect(
    loginDestination("?returnTo=" + encodeURIComponent("/admin/orders?status=ready"), ["orders.read"]),
  ).toBe("/admin/orders?status=ready");
});
it("reveals only the selected password and preserves its value", () => {
  render(
    <>
      <PasswordInput aria-label="First" autoComplete="current-password" />
      <PasswordInput aria-label="Second" />
    </>,
  );
  const first = screen.getByLabelText("First") as HTMLInputElement;
  fireEvent.change(first, { target: { value: "sample" } });
  fireEvent.click(screen.getAllByRole("button", { name: "Show password" })[0]);
  expect(first.type).toBe("text");
  expect(first.value).toBe("sample");
  expect(screen.getByLabelText("Second").getAttribute("type")).toBe("password");
});

it("keeps usable cards when a product detail fails and retries just that product", async () => {
  const second = { ...stock, id: "b", name: "Bowl", slug: "bowl" };
  let fail = true;
  const request = vi.spyOn(api, "request").mockImplementation(async (path) => {
    if (path === "/categories") return [];
    if (path.startsWith("/products?")) return { items: [stock, second], total: 2, limit: 12, offset: 0 };
    if (path === "/products/bowl") {
      if (fail) throw Error("unavailable");
      return second;
    }
    return stock;
  });
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })}
    >
      <Home />
    </QueryClientProvider>,
  );
  expect(await screen.findByRole("heading", { name: "Tote" })).toBeTruthy();
  fail = false;
  fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("heading", { name: "Bowl" })).toBeTruthy();
  expect(request.mock.calls.filter(([path]) => path === "/products/tote")).toHaveLength(1);
});
it.each([3, 8, 100])("limits the featured categories out of %i", async (count) => {
  const categories = Array.from({ length: count }, (_, i) => ({
    id: String(i),
    slug: "c-" + i,
    name: "Category " + i,
    featured: true,
    product_count: 1,
  }));
  vi.spyOn(api, "request").mockImplementation(async (path) =>
    path === "/categories" ? categories : { items: [], total: 0, limit: 12, offset: 0 },
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Home />
    </QueryClientProvider>,
  );
  await screen.findByText("Category 0");
  expect(screen.getAllByRole("link", { name: /Category [0-9]/ })).toHaveLength(Math.min(count, 8));
});

it("keeps staff refunds behind the protected route", () => {
  expect(
    loginDestination("?returnTo=" + encodeURIComponent("/admin/refunds?order_id=demo"), ["refunds.read"]),
  ).toBe("/admin/refunds?order_id=demo");
  expect(
    loginDestination("?returnTo=" + encodeURIComponent("/admin/refunds?order_id=demo"), ["orders.read"]),
  ).toBe("/orders");
});
