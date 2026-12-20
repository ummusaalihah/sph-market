// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api/client";
import { OffersStep } from "./product-offers";
import { PricingPage } from "./pricing";

const staff = vi.hoisted(() => ({
  role: "owner",
  permissions: ["inventory.read", "offers.read", "offers.activate", "offers.create", "offers.deactivate"],
}));
vi.mock("../auth/auth-context", () => ({ useAuth: () => ({ user: staff }) }));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  staff.role = "owner";
});
const variant = { id: "v", name: "Blue", sku: "BLUE", attributes: {}, is_active: true };
const item = {
  id: "product",
  name: "Bag",
  slug: "bag",
  variants: [variant],
  images: [],
  description: null,
  category_id: null,
  is_active: false,
};
const offer = {
  id: "old",
  variant_id: "v",
  purchase_type: "in_stock",
  batch_id: null,
  moq_campaign_id: null,
  min_order_quantity: 2,
  selling_price: "0.00",
  shipping_fee: "0.00",
  is_active: false,
  activation_issue: "Set and approve a selling price before activating this offer.",
};

function mount(page: React.ReactNode) {
  let rows = [offer];
  const changes: string[] = [];
  vi.spyOn(api, "request").mockImplementation(async (path, init) => {
    if (path === "/admin/inventory")
      return [{ variant_id: "v", product_name: "Bag", variant_name: "Blue", sku: "BLUE", is_active: true }];
    if (init?.method === "DELETE") {
      changes.push("delete " + path);
      rows = [];
      return { deleted: true };
    }
    if (init?.method === "POST") {
      changes.push("create " + path);
      rows = [{ ...offer, id: "new" }];
      return Array.isArray(JSON.parse(String(init.body))) ? rows : rows[0];
    }
    if (path.startsWith("/admin/offers/")) return rows[0];
    return { items: rows, total: rows.length, offset: 0, limit: 20 };
  });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      {page}
    </QueryClientProvider>,
  );
  return changes;
}
it("explains activation, confirms deletion and releases the same option for creation", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
  const calls = mount(<OffersStep product={item} dirty={() => {}} />);
  await screen.findByText(offer.activation_issue);
  expect((screen.getByRole("button", { name: "Activate" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByLabelText(/In stock/));
  fireEvent.click(screen.getByLabelText("All variants"));
  const create = screen.getByRole("button", { name: "Create purchase options" }) as HTMLButtonElement;
  expect(create.disabled).toBe(true);
  const remove = screen.getByText("Delete offer");
  fireEvent.click(remove);
  expect(confirm).toHaveBeenCalledWith(expect.stringContaining("Existing orders"));
  expect(calls).toHaveLength(0);
  fireEvent.click(remove);
  await waitFor(() => expect(create.disabled).toBe(false));
  fireEvent.click(create);
  await screen.findByText("1 purchase options saved.");
  expect(calls).toEqual(["delete /admin/offers/old", "create /admin/offers"]);
});
it("keeps a worker's deactivation permission separate from owner deletion", async () => {
  staff.role = "worker";
  mount(<OffersStep product={item} dirty={() => {}} />);
  await screen.findByText(offer.activation_issue);
  expect(screen.queryByText("Delete offer")).toBeNull();
});
it("prefills replacement details in the offers workspace", async () => {
  vi.spyOn(window, "confirm").mockReturnValue(true);
  const calls = mount(<PricingPage />);
  fireEvent.click(await screen.findByText("Manage"));
  fireEvent.click(await screen.findByText("Delete offer"));
  await screen.findByText(/Review the previous selection/);
  expect((screen.getByLabelText("Product and variant") as HTMLSelectElement).value).toBe("v");
  expect((screen.getByLabelText("Minimum quantity") as HTMLInputElement).value).toBe("2");
  fireEvent.click(screen.getByText("Create offer"));
  await waitFor(() => expect(calls).toEqual(["delete /admin/offers/old", "create /admin/offers"]));
});
