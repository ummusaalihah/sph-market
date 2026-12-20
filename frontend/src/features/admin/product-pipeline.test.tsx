// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, cleanup, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api, ApiClient, ApiError, fieldErrors } from "@/lib/api/client";
import { loginDestination } from "../auth/destination";
import { ProductWorkflow } from "./product-workflow";
import { OffersStep } from "./product-offers";
import { PriceEditor } from "./product-pricing";
import { ProductImages } from "./product-images";
import { combinations, suggestSku } from "./variant-options";

const { replace } = vi.hoisted(() => ({ replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));
vi.mock("../auth/auth-context", () => ({
  useAuth: () => ({
    user: {
      permissions: [
        "products.read",
        "products.create",
        "products.update",
        "categories.manage",
        "offers.read",
        "offers.create",
        "pricing.update",
      ],
    },
  }),
}));
const variants = ["Midnight Black", "Rose Pink", "Sage Green"].map((name, i) => ({
  id: String(i),
  name,
  sku: ["TMB-1200-BLK", "TMB-1200-PNK", "TMB-1200-GRN"][i],
  attributes: { color: name, size: "1.2L" },
  is_active: true,
}));
const product = {
  id: "tumbler",
  name: "Premium Insulated Stainless Steel Tumbler 1.2L",
  slug: "tumbler",
  variants,
  images: [],
  is_active: false,
  description: null,
  category_id: null,
};
function mount(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  sessionStorage.clear();
  history.replaceState(null, "", "/");
});
const enter = (label: RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const button = (name: string) => screen.getByRole("button", { name });

describe("product editor", () => {
  it("preserves a custom URL and category through draft creation and protects unsaved data", async () => {
    const request = vi
      .spyOn(api, "request")
      .mockImplementation(async (path, init) =>
        path === "/admin/products" ? product : init?.method ? { id: "drink", name: "Drinkware" } : [],
      );
    mount(<ProductWorkflow />);
    enter(/Product name/, product.name);
    expect((screen.getByLabelText(/Product URL/) as HTMLInputElement).value).toBe(
      "premium-insulated-stainless-steel-tumbler-1-2l",
    );
    enter(/Product URL/, "custom-tumbler");
    enter(/Product name/, "Tumbler!");
    expect(window.dispatchEvent(new Event("beforeunload", { cancelable: true }))).toBe(false);
    fireEvent.click(screen.getByText("Create a category"));
    enter(/New category name/, "Drinkware");
    fireEvent.click(button("Add"));
    await waitFor(() =>
      expect((screen.getByLabelText(/Category \(optional/) as HTMLSelectElement).value).toBe("drink"),
    );
    fireEvent.click(button("Save and continue"));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/products/tumbler/edit#variants"));
    expect(
      JSON.parse(String(request.mock.calls.find(([path]) => path === "/admin/products")?.[1]?.body)),
    ).toMatchObject({ slug: "custom-tumbler", category_id: "drink", name: "Tumbler!" });
  });
  it("reopens the stored editing step with persisted variants", async () => {
    sessionStorage.setItem("product-step:tumbler", "variants");
    vi.spyOn(api, "request").mockImplementation(async (path) =>
      path.endsWith("readiness") ? { ready: false, issues: [] } : path.endsWith("categories") ? [] : product,
    );
    mount(<ProductWorkflow id="tumbler" />);
    expect(await screen.findByText("TMB-1200-BLK")).toBeTruthy();
    expect(document.title).toContain("Variants and images");
  });
  it("reviews six distinct combinations and avoids SKU collisions", () => {
    const rows = combinations("tmb", "Black, Pink, black, Green", "1.2L,1.5L", []);
    expect(rows).toHaveLength(6);
    expect(new Set(rows.map((r) => r.sku)).size).toBe(6);
    expect(combinations("tmb", "Black", "1.2L", rows)).toHaveLength(0);
    expect(suggestSku("tmb", "black", ["TMB-BLACK"])).toBe("TMB-BLACK-2");
  });
  it("submits only the selected offers in one request", async () => {
    const request = vi
      .spyOn(api, "request")
      .mockImplementation(async (_, init) =>
        init?.method ? JSON.parse(String(init.body)) : { items: [], total: 0 },
      );
    mount(<OffersStep product={product} dirty={() => {}} />);
    fireEvent.click(screen.getByLabelText(/In stock/));
    fireEvent.click(screen.getByLabelText("All variants"));
    await waitFor(() =>
      expect((button("Create purchase options") as HTMLButtonElement).disabled).toBe(false),
    );
    fireEvent.click(button("Create purchase options"));
    expect(await screen.findByText("3 purchase options saved.")).toBeTruthy();
    expect(JSON.parse(String(request.mock.calls.find(([, init]) => init?.method)?.[1]?.body))).toEqual(
      variants.map((v) => ({
        variant_id: v.id,
        purchase_type: "in_stock",
        batch_id: null,
        moq_campaign_id: null,
        min_order_quantity: 1,
      })),
    );
  });
  it("previews and saves exact stock prices with fingerprints, invalidating stale results", async () => {
    const targets = variants.map((v) => ({
      id: v.id,
      label: v.name,
      purchase_type: "in_stock",
      selling_price: "0.00",
      shipping_fee: "0.00",
    }));
    const request = vi
      .spyOn(api, "request")
      .mockImplementation(async (path) => ({
        inputs: { selling_price: "10000.00", shipping_fee: "0.00" },
        breakdown: { unit_total: "10000.00" },
        fingerprint: path.split("/")[3].repeat(64),
      }));
    mount(<PriceEditor targets={targets} />);
    expect(screen.queryByLabelText(/Shipping fee/)).toBeNull();
    enter(/Selling price/, "10000");
    fireEvent.click(button("Preview calculation"));
    await screen.findByText(/Review all 3/);
    enter(/Selling price/, "11000");
    expect((button("Save pricing") as HTMLButtonElement).disabled).toBe(true);
    enter(/Selling price/, "10000");
    fireEvent.click(button("Preview calculation"));
    await screen.findByText(/Review all 3/);
    const save = button("Save pricing");
    fireEvent.click(save);
    fireEvent.click(save);
    await screen.findByText(/3 saved/);
    const writes = request.mock.calls.filter(([, init]) => init?.method === "PATCH");
    expect(writes).toHaveLength(3);
    writes.forEach(([, init], i) =>
      expect(JSON.parse(String(init?.body))).toEqual({
        pricing_mode: "fixed",
        selling_price: "10000",
        shipping_fee: "0.00",
        expected_fingerprint: String(i).repeat(64),
      }),
    );
  });
  it("retains only failed files and reuses the upload identifier", async () => {
    Object.defineProperty(URL, "createObjectURL", { value: () => "blob:preview", configurable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: vi.fn(), configurable: true });
    const request = vi
      .spyOn(api, "request")
      .mockResolvedValueOnce({})
      .mockRejectedValueOnce(new ApiError(502, "HTTP_ERROR", "Upload failed"))
      .mockResolvedValueOnce({});
    mount(<ProductImages product={product} />);
    fireEvent.change(screen.getByLabelText(/Drop images/), {
      target: { files: [new File(["a"], "a.png"), new File(["b"], "b.png")] },
    });
    fireEvent.click(button("Upload selected images (2)"));
    fireEvent.click(await screen.findByText("Retry"));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(3));
    const keys = request.mock.calls.map(([, init]) => (init?.body as FormData).get("upload_id"));
    expect(keys[0]).not.toBe(keys[1]);
    expect(keys[1]).toBe(keys[2]);
  });
  it("refreshes concurrent mutations once without replay or editor redirection", async () => {
    const transport = vi.fn<typeof fetch>(async (path) =>
      String(path).endsWith("/refresh")
        ? Response.json({ access_token: "fresh" })
        : new Response(null, { status: 401 }),
    );
    const client = new ApiClient(transport),
      expired = vi.fn();
    client.setUnauthorizedHandler(expired);
    client.setToken("old");
    const responses = await Promise.allSettled(
      ["/a", "/b"].map((path) => client.request(path, { method: "POST" }, { recoverMutation: true })),
    );
    expect(responses.every((r) => r.status === "rejected" && r.reason.code === "RETRY_REQUIRED")).toBe(true);
    expect(expired).not.toHaveBeenCalled();
    expect(transport).toHaveBeenCalledTimes(3);
    expect(loginDestination("?returnTo=%2Fproducts%2F123%2Fedit%23pricing")).toBe(
      "/products/123/edit#pricing",
    );
    expect(loginDestination("?returnTo=//evil.test")).toBe("/dashboard");
    expect(fieldErrors([{ loc: ["body", "items", 1, "sku"], message: "Duplicate" }])).toEqual({
      "items.1.sku": "Duplicate",
    });
  });
});
