import { describe, expect, it } from "vitest";
import { imagesForVariant, type ProductDetail } from "./contracts";

const detail = {
  images: [
    { id: "generic", variant_id: null, image_url: "/generic.png", alt_text: null, sort_order: 0 },
    { id: "blue-second", variant_id: "blue", image_url: "/blue-two.png", alt_text: null, sort_order: 2 },
    { id: "red", variant_id: "red", image_url: "/red.png", alt_text: null, sort_order: 0 },
    { id: "blue-first", variant_id: "blue", image_url: "/blue-one.png", alt_text: null, sort_order: 1 },
  ],
} as ProductDetail;

describe("storefront variant images", () => {
  it("shows the selected variant first, then shared product images", () => {
    expect(imagesForVariant(detail, "blue").map(image => image.id)).toEqual(["blue-first", "blue-second", "generic"]);
    expect(imagesForVariant(detail, "red").map(image => image.id)).toEqual(["red", "generic"]);
  });

  it("uses shared images when a variant has none", () => {
    expect(imagesForVariant(detail, "green").map(image => image.id)).toEqual(["generic"]);
  });
});
