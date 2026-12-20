// @vitest-environment jsdom
import { afterEach, describe, it, expect, vi } from "vitest";
import { cleanup, render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import Home from "@/app/(store)/store-page";
import { api } from "@/lib/api/client";

function renderCollection(count: number, failed = false) {
  const items = Array.from({ length: count }, (_, n) => ({
    id: String(n),
    name: "Product " + n,
    slug: "p-" + n,
  }));
  vi.spyOn(api, "request").mockImplementation(async (path: string) => {
    if (path === "/categories") return [];
    if (failed) throw Error("unavailable");
    if (path.startsWith("/products?"))
      return { items: items.slice(0, 12), total: count, limit: 12, offset: 0 };
    const i = Number(path.split("-").pop());
    return {
      ...items[i],
      images: [{ id: "photo", image_url: "https://example.test/" + i + ".jpg", variant_id: null }],
      offers: [{ id: "test", purchase_type: "in_stock", selling_price: "4200.00", variant_id: "v" }],
    };
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  render(
    <QueryClientProvider client={client}>
      <Home />
    </QueryClientProvider>,
  );
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
describe("collection sizes", () => {
  it("distinguishes a genuinely empty catalogue from an API error", async () => {
    renderCollection(0);
    expect(await screen.findByText(/No products available/)).toBeTruthy();
    expect(screen.queryByRole("img")).toBeNull();
  });
  it("provides a retry after failure", async () => {
    renderCollection(0, true);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryByText(/No products available/)).toBeNull();
  });
  it("replaces a broken hero and shows each small-catalogue product once", async () => {
    renderCollection(3);
    await screen.findByRole("heading", { name: "Product 2" });
    const hero = screen.getByRole("link", { name: /Product 0.*→/ });
    fireEvent.error(hero.querySelector("img")!);
    await waitFor(() => expect(screen.getByRole("link", { name: /Product 1.*→/ })).toBeTruthy());
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(3);
  });
  it("does not repeat new arrivals on larger shelves", async () => {
    renderCollection(14);
    await screen.findByRole("heading", { name: "Product 11" });
    const names = screen.getAllByRole("heading", { level: 3 }).map((n) => n.textContent);
    expect(new Set(names).size).toBe(names.length);
    expect(screen.getByRole("heading", { name: "New arrivals" })).toBeTruthy();
  });
});
