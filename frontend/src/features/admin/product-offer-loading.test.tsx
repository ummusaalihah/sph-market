// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api/client";
import { useOptions } from "./product-offers";
import { useAdminMutation } from "./shared";

vi.mock("../auth/auth-context", () => ({
  useAuth: () => ({ user: { role: "owner", permissions: ["offers.read"] } }),
}));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("loads all 17 variants in a single product request when the offers fit on one page", async () => {
  const variants = Array.from({ length: 17 }, (_, i) => ({
    id: String(i),
    sku: String(i),
    name: String(i),
    attributes: {},
    is_active: true,
  }));
  const items = variants.map((v) => ({ id: v.id, variant_id: v.id }));
  const request = vi.spyOn(api, "request").mockResolvedValue({
    items: [...items, { id: "unrelated", variant_id: "another-product" }],
    total: items.length + 1,
  });
  const client = new QueryClient();
  const { result } = renderHook(
    () =>
      useOptions({
        id: "cup",
        name: "Cup",
        slug: "cup",
        description: null,
        category_id: null,
        variants,
        images: [],
        is_active: false,
      }),
    {
      wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
    },
  );
  await waitFor(() => expect(result.current.offers).toHaveLength(17));
  expect(request).toHaveBeenCalledTimes(1);
  expect(request).toHaveBeenCalledWith("/admin/offers?product_id=cup&limit=100&offset=0");
});

it.each([false, true])("refreshes once per batch, including partial failure (%s)", async (fail) => {
  const client = new QueryClient();
  const refresh = vi.spyOn(client, "invalidateQueries");
  const save = vi.spyOn(api, "request").mockResolvedValue({ id: "saved" });
  const { result } = renderHook(() => useAdminMutation(), {
    wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
  });
  const request = { method: "POST" as const, path: "/admin/products/cup/variants" };
  await act(async () => {
    await result.current.execute({ ...request, batch: "more" });
    expect(refresh).not.toHaveBeenCalled();
    if (fail) save.mockRejectedValueOnce(new Error("unavailable"));
    const saved = await result.current.execute({ ...request, batch: fail ? "more" : "last" });
    expect(Boolean(saved)).toBe(!fail);
  });
  expect(refresh).toHaveBeenCalledTimes(1);
});
