// @vitest-environment jsdom
import { afterEach, describe, it, expect, vi } from "vitest";
import { cleanup, render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import Checkout from "@/app/(store)/checkout/page";
import { ApiError } from "@/lib/api/client";
const mocks = vi.hoisted(() => ({
  quote: vi.fn(),
  guest: vi.fn(),
  removeMany: vi.fn(),
  router: { replace: vi.fn() },
  lines: [
    {
      offerId: "a",
      variantId: "aa",
      productName: "Tote",
      quantity: 1,
      unitPrice: "4200.00",
      unitShippingFee: "0.00",
    },
  ],
}));
vi.mock("next/navigation", () => ({ useRouter: () => mocks.router }));
vi.mock("./cart-context", () => ({
  useCart: () => ({ ready: true, lines: mocks.lines, removeMany: mocks.removeMany }),
}));
vi.mock("./availability", () => ({
  useAvailability: () => ({ checking: false, blocked: new Map(), eligible: mocks.lines }),
}));
vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  quoteCart: mocks.quote,
}));
vi.mock("./journey", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./journey")>()),
  guest: mocks.guest,
}));
function show() {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <Checkout />
    </QueryClientProvider>,
  );
}
const group = {
  key: "stock",
  purchase_type: "in_stock",
  total_amount: "4200.00",
  required_initial_payment: "4200.00",
  shipping_total: "0.00",
  items: [
    {
      offer_id: "a",
      unit_price: "4200.00",
      unit_shipping_fee: "0.00",
      product_name: "Tote",
      variant_name: "Olive",
      quantity: 1,
    },
  ],
};
const quote = {
  quote_token: "signed",
  expires_at: new Date(Date.now() + 900000).toISOString(),
  groups: [group],
};
afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.resetAllMocks();
});
describe("checkout confirmation", () => {
  it("automatically quotes once, uses one full payment and leaves consent optional", async () => {
    mocks.quote.mockResolvedValue(quote);
    show();
    expect(await screen.findByText(/Due now/)).toBeTruthy();
    expect(mocks.quote).toHaveBeenCalledTimes(1);
    expect(screen.getAllByRole("checkbox")).toHaveLength(1);
    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(false);
    expect(screen.queryByRole("spinbutton")).toBeNull();
    expect(screen.getByRole("button", { name: "Proceed to payment" })).toBeTruthy();
  });
  it("holds retry until Retry-After without clearing customer details", async () => {
    mocks.quote.mockRejectedValue(new ApiError(429, "RATE", "wait", undefined, undefined, 45));
    show();
    fireEvent.change(screen.getByLabelText("Full name"), { target: { value: "Test Buyer" } });
    await screen.findByText(/retry in 45 seconds/);
    expect(screen.queryByText("Try again")).toBeNull();
    expect(screen.getByDisplayValue("Test Buyer")).toBeTruthy();
    expect(mocks.quote).toHaveBeenCalledTimes(1);
  });
  it("recovers a lost creation response without submitting a second order", async () => {
    sessionStorage.setItem("sph-create-retry", "opaque-retry");
    mocks.guest.mockResolvedValue({ created: true, offers: ["a"] });
    show();
    await waitFor(() => expect(mocks.removeMany).toHaveBeenCalledWith(["a"]));
    expect(mocks.router.replace).toHaveBeenCalledWith("/my-orders");
    expect(mocks.quote).not.toHaveBeenCalled();
    expect(mocks.guest).toHaveBeenCalledTimes(1);
  });
});
