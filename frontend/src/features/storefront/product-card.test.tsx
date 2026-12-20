// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api/client";
import { CartProvider } from "./cart-context";
import type { ProductDetail } from "./contracts";
import { ProductCard } from "./ui";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  sessionStorage.clear();
  vi.restoreAllMocks();
});

it("keeps descriptions off cards and adds stock through the trolley icon", async () => {
  const item: ProductDetail = {
    id: "t",
    name: "Tote",
    slug: "tote",
    description: "Long product details",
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
  vi.stubGlobal("localStorage", sessionStorage);
  vi.spyOn(api, "request").mockResolvedValue(item);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CartProvider>
        <ProductCard item={item} />
      </CartProvider>
    </QueryClientProvider>,
  );
  const trolley = await screen.findByRole("button", { name: "Add to cart · Tote" });
  expect(trolley.querySelector("svg")).toBeTruthy();
  expect(trolley.textContent).toBe("");
  expect(screen.getByRole("article").textContent).not.toMatch(/Long product details|In stock|Default/i);
  fireEvent.click(trolley);
  expect(JSON.parse(localStorage.getItem("sph-cart-v1")!)[0]).toMatchObject({ offerId: "a", quantity: 1 });
  expect(screen.queryByText(/View cart/i)).toBeNull();
});
