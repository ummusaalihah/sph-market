// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import CartPage from "./page";

const cart = vi.hoisted(() => ({
  value: {
    ready: true,
    lines: [] as unknown[],
    update: vi.fn(),
    remove: vi.fn(),
  },
}));
vi.mock("@/features/storefront/cart-context", () => ({ useCart: () => cart.value }));

function show() {
  render(<QueryClientProvider client={new QueryClient()}><CartPage /></QueryClientProvider>);
}

afterEach(() => { cleanup(); cart.value.ready = true; cart.value.lines = []; });

describe("cart checkout entry", () => {
  it("shows checkout navigation for a restored populated cart", () => {
    cart.value.lines = [{ offerId: "offer-1", productSlug: "linen-bag", productName: "Linen bag", variantId: "variant-1", variantName: "Green", purchaseType: "in_stock", unitPrice: "100.00", unitShippingFee: "0.00", quantity: 2 }];
    show();
    expect(screen.getByRole("link", { name: /continue to checkout/i }).getAttribute("href")).toBe("/checkout");
  });

  it("waits for restoration and directs an empty cart to products", () => {
    cart.value.ready = false;
    show();
    expect(screen.getByRole("status").textContent).toContain("Loading cart");
    expect(screen.queryByRole("link", { name: /continue to checkout/i })).toBeNull();
    cleanup();
    cart.value.ready = true;
    show();
    expect(screen.getByRole("link", { name: /explore products/i }).getAttribute("href")).toBe("/shop");
    expect(screen.queryByRole("link", { name: /continue to checkout/i })).toBeNull();
  });
});
