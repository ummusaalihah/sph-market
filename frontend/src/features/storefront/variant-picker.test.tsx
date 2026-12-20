// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { CartProvider } from "./cart-context";
import type { ProductDetail } from "./contracts";
import { Add } from "./shopping";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

it("selects a sole offer with the variant and requires a choice for multiple offers", () => {
  vi.stubGlobal("localStorage", sessionStorage);
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  const stock = {
    id: "a",
    variant_id: "pink",
    purchase_type: "in_stock" as const,
    selling_price: "7000.00",
    shipping_fee: "0.00",
    batch_id: null,
    moq_campaign_id: null,
    min_order_quantity: 2,
    group_key: "in_stock",
  };
  const item: ProductDetail = {
    id: "t",
    name: "Tumbler",
    slug: "tumbler",
    description: null,
    category_id: null,
    images: [],
    variants: ["pink", "green", "black"].map((id) => ({ id, name: id, attributes: {}, sku: id })),
    offers: [
      stock,
      { ...stock, id: "b", variant_id: "green" },
      {
        ...stock,
        id: "c",
        variant_id: "green",
        purchase_type: "preorder",
        group_key: "preorder",
        min_order_quantity: 1,
      },
    ],
  };
  render(
    <CartProvider>
      <Add p={item} offers={item.offers} />
    </CartProvider>,
  );
  const button = (name: RegExp) => screen.getByRole("button", { name }) as HTMLButtonElement;
  fireEvent.click(button(/Add to cart ·/));
  expect(button(/black/).disabled).toBe(true);
  fireEvent.click(button(/pink.*7,000/));
  expect(button(/^Add to cart$/).disabled).toBe(false);
  expect(button(/Buy now/).disabled).toBe(false);
  expect((screen.getByRole("spinbutton") as HTMLInputElement).value).toBe("2");
  fireEvent.click(button(/Increase quantity/));
  fireEvent.click(button(/pink/));
  expect((screen.getByRole("spinbutton") as HTMLInputElement).value).toBe("3");
  fireEvent.click(button(/green/));
  expect(button(/^Add to cart$/).disabled).toBe(true);
  expect(button(/Buy now/).disabled).toBe(true);
  fireEvent.click(button(/Available now.*Select/));
  fireEvent.click(button(/^Add to cart$/));
  expect(JSON.parse(localStorage.getItem("sph-cart-v1")!)[0]).toMatchObject({
    offerId: "b",
    variantId: "green",
    quantity: 2,
  });
});
