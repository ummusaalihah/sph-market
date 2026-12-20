// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SettingsPage } from "@/features/admin/settings";
import { api } from "@/lib/api/client";
import { CartProvider } from "./cart-context";
import { StoreShell } from "./ui";

vi.mock("@/features/auth/auth-context", () => ({
  useAuth: () => ({ user: { permissions: ["settings.read", "settings.update"] } }),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/faq",
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("routes WhatsApp to the editable bot link and keeps owner requests separate", async () => {
  const contacts = {
    whatsapp_number: "+12025550123",
    whatsapp_bot_number: "+12025550123",
    support_email: "support@sphmarket.com",
    updated_at: "2026-01-01T00:00:00Z",
    price_update_mode: "approval",
  };
  vi.spyOn(window, "confirm").mockReturnValue(true);
  const edits: unknown[] = [];
  vi.spyOn(api, "request").mockImplementation(async (path, init) => {
    if (path === "/store/config")
      return {
        ...contacts,
        whatsapp_number: contacts.whatsapp_number.slice(1),
        whatsapp_bot_number: contacts.whatsapp_bot_number.slice(1),
      };
    if (init?.method === "PATCH") {
      const patch = JSON.parse(String(init.body));
      edits.push(patch);
      Object.assign(contacts, patch);
    }
    return { ...contacts };
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CartProvider>
        <StoreShell>
          <SettingsPage />
        </StoreShell>
      </CartProvider>
    </QueryClientProvider>,
  );
  const header = within(screen.getByRole("banner"));
  const whatsapp = await header.findByRole("link", { name: "WhatsApp" });
  expect(whatsapp.getAttribute("href")).toBe("https://wa.me/12025550123");
  expect(screen.getByText("support@sphmarket.com").getAttribute("href")).toBe("mailto:support@sphmarket.com");
  fireEvent.change(await screen.findByLabelText("WhatsApp bot number"), {
    target: { value: "+12025550124" },
  });
  fireEvent.change(screen.getByLabelText("Support email"), { target: { value: "help@example.com" } });
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await waitFor(() => expect(whatsapp.getAttribute("href")).toBe("https://wa.me/12025550124"));
  expect(header.getByRole("link", { name: "Custom requests" }).getAttribute("href")).toContain(
    "https://wa.me/12025550123?text=",
  );
  expect(screen.getByText("help@example.com").getAttribute("href")).toBe("mailto:help@example.com");
  expect(edits).toEqual([{ whatsapp_bot_number: "+12025550124", support_email: "help@example.com" }]);
});
