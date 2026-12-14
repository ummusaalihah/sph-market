import { describe, expect, it } from "vitest";
import { visibleNavigation } from "./items";

describe("permission-aware navigation", () => {
  it("shows only sections granted by the API", () => {
    expect(visibleNavigation(["dashboard.read", "orders.read"]).map(item => item.label)).toEqual(["Dashboard", "Orders"]);
    expect(visibleNavigation([])).toEqual([]);
  });
});
