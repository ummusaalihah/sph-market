import { describe, expect, it } from "vitest";
import { productSchema, suggestSlug } from "./contracts";

describe("catalogue setup", () => {
  it("generates a valid page address from a product name", () => {
    const slug = suggestSlug("  Côte d'Ivoire / Blue Tote  ");
    expect(slug).toBe("cote-d-ivoire-blue-tote");
    expect(productSchema.safeParse({ name: "Blue Tote", slug, category_id: "", description: "" }).success).toBe(true);
  });
});
