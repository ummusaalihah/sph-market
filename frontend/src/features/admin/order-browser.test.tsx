// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, cleanup, fireEvent, waitFor } from "@testing-library/react";
import { vi, expect, it, afterEach } from "vitest";
import { api } from "@/lib/api/client";
import { OrderBrowser, nextStep } from "./order-browser";
import { Confirmation, confirmAction } from "@/components/confirmation";

vi.mock("@/features/auth/auth-context", () => ({
  useAuth: () => ({ user: { permissions: ["orders.read", "reports.orders.read"] } }),
}));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("keeps payment review separate from readiness", () => {
  expect(nextStep("pending", "Review required", "in_stock")).toMatch(/Review payment/);
  expect(nextStep("ready", "Part paid", "preorder")).toMatch(/Collect balance/);
  expect(nextStep("ready", "Paid", "preorder")).toMatch(/Confirm handover/);
});

it("exports the entire filtered set, including a fixed batch", async () => {
  vi.spyOn(api, "request").mockResolvedValue({
    items: [],
    counts: { all: 3, review: 2 },
    total: 0,
    limit: 20,
    offset: 0,
  });
  const download = vi.spyOn(api, "download").mockRejectedValue(new Error());
  render(
    <QueryClientProvider client={new QueryClient()}>
      <OrderBrowser scope={{ batch_id: "batch" }} />
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole("button", { name: /Payment review 2/ }));
  fireEvent.change(screen.getByLabelText("Product, variant or SKU"), { target: { value: "Tea & coffee" } });
  fireEvent.click(screen.getByText("Export CSV"));
  await waitFor(() => expect(download).toHaveBeenCalled());
  const url = new URL(download.mock.calls[0][0], "http://localhost");
  expect(Object.fromEntries(url.searchParams)).toEqual({
    batch_id: "batch",
    queue: "review",
    product: "Tea & coffee",
    view: "orders",
  });
});

it("cancels a branded confirmation without using browser prompts", async () => {
  render(<Confirmation />);
  const dialog = document.querySelector("dialog")!;
  dialog.showModal = () => {
    dialog.open = true;
  };
  const result = confirmAction("Remove this item?");
  expect(screen.getByRole("dialog").textContent).toContain("Remove this item?");
  dialog.returnValue = "cancel";
  dialog.open = false;
  fireEvent(dialog, new Event("close"));
  expect(await result).toBe(false);
});
