// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api/client";
import { CurrencyRates } from "./currency-rates";

const state = vi.hoisted(() => ({ search: "", edit: true }));
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(state.search) }));
vi.mock("@/features/auth/auth-context", () => ({
  useAuth: () => ({
    user: {
      permissions: state.edit ? ["exchange_rates.read", "exchange_rates.update"] : ["exchange_rates.read"],
    },
  }),
}));
beforeEach(() => {
  Object.defineProperty(HTMLDialogElement.prototype, "showModal", {
    configurable: true,
    value: function (this: HTMLDialogElement) {
      this.open = true;
    },
  });
  Object.defineProperty(HTMLDialogElement.prototype, "close", {
    configurable: true,
    value: function (this: HTMLDialogElement) {
      this.open = false;
    },
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  state.search = "";
  state.edit = true;
});
function setup() {
  const posts: string[] = [];
  const request = vi.spyOn(api, "request").mockImplementation(async (path, init) => {
    if (init?.method === "POST") posts.push(path);
    if (path === "/admin/currencies")
      return [
        {
          currency_code: "USD",
          update_mode: "manual",
          rate: "1510.30000000",
          source: "Supplier",
          revision: 3,
          affected: 4,
          status: "active",
          provider: "ExchangeRate-API",
        },
      ];
    if (path.endsWith("/test"))
      return { rate: "1530", observed_at: "2026-01-01T00:00:00Z", stale: true, max_age_minutes: 120 };
    return { rate: "1520.45" };
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CurrencyRates />
    </QueryClientProvider>,
  );
  return { request, posts };
}
it("opens a prefilled rate editor, confirms impact and submits decimal strings", async () => {
  const { request } = setup();
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
  const table = await screen.findByRole("table");
  fireEvent.click(within(table).getByRole("button", { name: "Edit USD rate" }));
  const dialog = screen.getByRole("dialog", { name: "Edit USD rate" });
  const rate = within(dialog).getByLabelText("Rate to NGN") as HTMLInputElement;
  expect(rate.value).toBe("1510.3");
  expect((within(dialog).getByLabelText("Source") as HTMLInputElement).value).toBe("Supplier");
  fireEvent.change(rate, { target: { value: "1520.45" } });
  fireEvent.click(within(dialog).getByText("Save manual rate"));
  await screen.findByText(/USD saved/);
  expect(confirm).toHaveBeenCalledWith(expect.stringContaining("4 calculated offers"));
  const body = request.mock.calls.find(([path]) => path.endsWith("/manual"))?.[1]?.body;
  expect(JSON.parse(String(body))).toEqual({ base_currency: "USD", rate: "1520.45", source: "Supplier" });
  expect(screen.queryByRole("dialog")).toBeNull();
});
it("opens the linked currency and keeps stale test quotes out of pricing", async () => {
  state.search = "currency=USD";
  const { posts } = setup();
  fireEvent.click(await screen.findByText("Test connection"));
  await screen.findByText(/Too old for the 120-minute limit/);
  expect((screen.getByText("Enable automatic") as HTMLButtonElement).disabled).toBe(true);
  expect(posts).toEqual(["/admin/currencies/USD/test"]);
});
it("hides editing from read-only staff even on deep links", async () => {
  state.edit = false;
  state.search = "currency=USD";
  setup();
  await screen.findByRole("table");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});
