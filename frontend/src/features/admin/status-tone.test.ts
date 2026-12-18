import { describe, expect, it } from "vitest";
import { statusTone } from "./shared";

describe("operational status colors", () => {
  it("distinguishes verified success, review, failure, progress and closure", () => {
    expect(statusTone("successful")).toContain("green");
    expect(statusTone("needs_review")).toContain("amber");
    expect(statusTone("failed")).toContain("red");
    expect(statusTone("in_transit")).toContain("sky");
    expect(statusTone("cancelled")).toContain("slate");
    expect(statusTone("expired")).toContain("slate");
  });
});
