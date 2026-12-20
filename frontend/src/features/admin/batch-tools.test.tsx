// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { api } from "@/lib/api/client";
import { batchFilters, Duplicate, OfferDesk } from "./batch-tools";
const staff = vi.hoisted(() => ({
  permissions: [
    "pricing.update",
    "pricing.approve",
    "offers.activate",
    "moq_campaigns.manage",
    "batches.open",
  ],
}));
vi.mock("../auth/auth-context", () => ({ useAuth: () => ({ user: staff }) }));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
const batch = {
  name: "Sea",
  reference: "B",
  id: "b",
  products: 1,
  pricing: 1,
  orders: 0,
  description: null,
  status: "draft",
  shipping_method: "sea",
  version: 1,
  closes_at: "2099-12-01T12:00:00Z",
  estimated_arrival_at: null,
};
const offer = {
  id: "one",
  product: "Tote",
  variant: "Black",
  sku: "ABC",
  price: "500.00",
  shipping: "20.00",
  campaign: "Shared",
  campaign_id: "g",
  stamp: "a",
  active: false,
  overlap: ["Spring"],
};
const plan = {
  offers: [
    offer,
    {
      ...offer,
      id: "two",
      sku: "DEF",
      variant: "Rose",
      stamp: "b",
      issue: "Awaiting approval",
      pending: "650.00",
      proposal_key: "b".repeat(64),
      proposed_shipping: "40.00",
    },
  ],
  campaigns: [{ id: "g", name: "Shared", mode: "pooled", minimum: 8, status: "draft", version: 1 }],
  version: 1,
};
function setup(node: React.ReactNode) {
  vi.spyOn(api, "request").mockResolvedValue(plan);
  render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);
}
it("separates expired batches awaiting closure from the next 48 hours", () => {
  const now = Date.parse(batch.closes_at);
  expect(batchFilters(now)["Awaiting closure"]({ ...batch, status: "open" })).toBe(true);
  expect(batchFilters(now)["Closing in 48h"]({ ...batch, status: "open" })).toBe(false);
  expect(batchFilters(now - 1)["Closing in 48h"]({ ...batch, status: "open" })).toBe(true);
});
it("requires fresh dates and a target review when part of a group is excluded", async () => {
  setup(<Duplicate source={batch} cancel={() => {}} saved={() => {}} />);
  const close = await screen.findByLabelText(/New deadline/);
  expect((close as HTMLInputElement).value).toBe("");
  fireEvent.click(screen.getAllByRole("checkbox")[0]);
  expect((screen.getByLabelText(/I reviewed the target/) as HTMLInputElement).required).toBe(true);
  fireEvent.change(screen.getByLabelText("Freight"), { target: { value: "air" } });
  expect((screen.getByLabelText("Shipping ₦") as HTMLInputElement).value).toBe("");
});
it("selects eligible offers only and identifies unapproved shipping", async () => {
  setup(<OfferDesk batch={batch} />);
  fireEvent.click(await screen.findByText("Select eligible results"));
  expect(screen.getByText("Open batch and activate 1 offer")).toBeTruthy();
  expect(screen.getByText("Approve price")).toBeTruthy();
  expect(screen.getAllByText(/Also offered in Spring/)).toHaveLength(2);
});
