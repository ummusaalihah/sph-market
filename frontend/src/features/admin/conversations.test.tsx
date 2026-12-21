// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import { Conversations } from "./conversations";

const execute = vi.hoisted(() => vi.fn().mockResolvedValue({ id: "one" }));
vi.mock("./shared", () => ({
  ErrorNotice: () => null,
  useAllowed: () => false,
  useAdminMutation: () => ({ execute, pending: false }),
}));
vi.mock("@/lib/api/client", () => ({
  api: {
    request: async (path: string) =>
      path.includes("/one?")
        ? {
            id: "one",
            name: "demo-One",
            mode: "bot",
            messages: [
              {
                id: 1,
                status: "delivered",
                direction: "bot",
                stamp: "2026-01-01T00:00:00Z",
                content: { kind: "buttons", text: "Welcome", choices: [{ id: "12:2", title: "Shop" }] },
              },
            ],
          }
        : [{ id: "one", name: "demo-One", mode: "bot" }],
  },
}));

afterEach(() => {
  cleanup();
  execute.mockClear();
});
function renderChat(simulator: boolean) {
  HTMLElement.prototype.scrollIntoView = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Conversations simulator={simulator} />
    </QueryClientProvider>,
  );
}

it("submits stable reply IDs through the simulator", async () => {
  renderChat(true);
  fireEvent.click(await screen.findByText("demo-One"));
  fireEvent.click(await screen.findByText("1. Shop"));
  await waitFor(() =>
    expect(execute).toHaveBeenCalledWith(
      expect.objectContaining({
        path: "/dev/whatsapp/messages",
        body: expect.objectContaining({ sender: "demo-One", content: { kind: "button", text: "12:2" } }),
      }),
    ),
  );
});

it("separates private notes from customer replies", async () => {
  renderChat(false);
  fireEvent.click(await screen.findByText("demo-One"));
  fireEvent.click(await screen.findByLabelText("Internal note"));
  fireEvent.change(screen.getByLabelText("Message"), { target: { value: "For staff" } });
  fireEvent.click(screen.getByText("Save note"));
  expect(execute).toHaveBeenCalledWith(
    expect.objectContaining({
      path: "/admin/conversations/one",
      body: expect.objectContaining({ action: "note", text: "For staff" }),
    }),
  );
  expect(screen.queryByText("Diagnostics")).toBeNull();
});

it("rejects unsupported uploads locally and hides the upload control from staff", async () => {
  renderChat(true);
  const input = screen.getByLabelText(/Attach a private reference/);
  fireEvent.change(input, {
    target: { files: [new File(["unsafe"], "example.svg", { type: "image/svg+xml" })] },
  });
  expect(await screen.findByText(/Choose a JPEG/)).toBeTruthy();
  expect(execute).not.toHaveBeenCalled();
  cleanup();
  renderChat(false);
  expect(screen.queryByLabelText(/Attach a private reference/)).toBeNull();
});
