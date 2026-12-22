// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SettingsPage } from "@/features/admin/settings";
import Shop from "@/app/(store)/shop/store-page";
import { api } from "@/lib/api/client";
import { CustomRequest, Footer } from "./discovery";

vi.mock("@/features/auth/auth-context", () => ({
  useAuth: () => ({ user: { permissions: ["settings.read", "settings.update"] } }),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams("category=bags"),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function show(children: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      {children}
    </QueryClientProvider>,
  );
}

it("uses the public contact for editable requests and keeps Login in the footer", async () => {
  vi.spyOn(api, "request").mockResolvedValue({ whatsapp_number: "12025550123" });
  show(
    <>
      <CustomRequest context="Bag & hat" />
      <Footer />
    </>,
  );
  const link = await screen.findByRole("link", { name: /Chat with us on WhatsApp/ });
  const url = new URL(link.getAttribute("href")!);
  expect(url.origin + url.pathname).toBe("https://wa.me/12025550123");
  expect(url.searchParams.get("text")).toContain("Bag & hat");
  expect(screen.getByRole("link", { name: "Login" }).getAttribute("href")).toBe("/login");
  expect(screen.getByRole("link", { name: "Custom requests" }).getAttribute("href")).toContain(
    "https://wa.me/12025550123?text=",
  );
});

it("starts with collapsed filters and opens product details without cart actions", async () => {
  const bag = { name: "Bag", slug: "bag", id: "1", images: [], variants: [], offers: [] };
  vi.spyOn(api, "request").mockImplementation(async (path) =>
    path === "/categories" ? [] : path === "/products/bag" ? bag : { items: [bag], total: 1 },
  );
  show(<Shop />);
  const toggle = screen.getByRole("button", { name: /Filters \(1\)/ });
  expect(toggle.getAttribute("aria-expanded")).toBe("false");
  expect(screen.queryByRole("combobox", { name: "Category" })).toBeNull();
  fireEvent.click(toggle);
  expect(screen.getByRole("combobox", { name: "Category" })).toBeTruthy();
  fireEvent.click(toggle);
  expect(toggle.getAttribute("aria-expanded")).toBe("false");
  expect((await screen.findByRole("link", { name: "Bag" })).getAttribute("href")).toBe("/shop/bag");
  expect(screen.queryByRole("button", { name: /Add to cart/ })).toBeNull();
});

it("saves only the edited contact and refreshes custom request links", async () => {
  const settings = {
    whatsapp_number: "+12025550123",
    price_update_mode: "approval",
    default_markup_percentage: "0",
    exchange_rate_buffer_percentage: "0",
    rate_refresh_interval_minutes: 60,
    rate_max_age_minutes: 120,
    standard_refund_percentage: "90",
    preorder_deposit_percentage: "50",
    quote_validity_minutes: 15,
    updated_at: "2026-01-01T00:00:00Z",
  };
  vi.spyOn(window, "confirm").mockReturnValue(true);
  const changes: unknown[] = [];
  vi.spyOn(api, "request").mockImplementation(async (path, init) => {
    if (path === "/store/config") return { whatsapp_number: settings.whatsapp_number.slice(1) };
    if (init?.method === "PATCH") {
      const patch = JSON.parse(String(init.body));
      changes.push(patch);
      Object.assign(settings, patch);
    }
    return { ...settings };
  });
  show(
    <>
      <SettingsPage />
      <CustomRequest />
    </>,
  );
  const field = await screen.findByLabelText("WhatsApp number");
  const button = screen.getByRole("button", { name: "Save settings" });
  fireEvent.change(field, { target: { value: "invalid" } });
  fireEvent.click(button);
  await screen.findByText(/Enter a WhatsApp number/);
  expect(changes).toHaveLength(0);
  fireEvent.change(field, { target: { value: "+12025550124" } });
  fireEvent.click(button);
  await screen.findByRole("link", { name: /Chat with us on WhatsApp/ });
  await waitFor(() =>
    expect(screen.getByRole("link", { name: /Chat with us on WhatsApp/ }).getAttribute("href")).toContain(
      "https://wa.me/12025550124?",
    ),
  );
  expect(changes).toEqual([{ whatsapp_number: "+12025550124" }]);
});
