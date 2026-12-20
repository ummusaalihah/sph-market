import { existsSync } from "node:fs";
import { expect, it } from "vitest";
import { productMetadata, privateRobots } from "./store-metadata";
import robots from "@/app/robots";
it("shares a public cover and omits signed private image URLs", () => {
  const item = {
    id: "1",
    slug: "tumbler",
    name: "Tumbler",
    category_id: null,
    description: "Stainless steel",
    variants: [],
    offers: [],
    images: [
      {
        id: "photo",
        image_url: "https://public.example.test/cover.png",
        variant_id: null,
        alt_text: null,
        sort_order: 0,
      },
    ],
  };
  const { metadata, structured } = productMetadata(item);
  expect(metadata.title).toEqual({ absolute: "Tumbler | SPH Market" });
  expect(metadata.openGraph?.images).toEqual([item.images[0].image_url]);
  expect(structured.url).toMatch(/\/shop\/tumbler$/);
  item.images[0].image_url += "?signature=private";
  expect(productMetadata(item).metadata.openGraph?.images).toEqual([]);
});
it("keeps private routes out of crawler rules and supplies icons", () => {
  expect(privateRobots.index).toBe(false);
  expect(robots().rules).toMatchObject({ allow: ["/$", "/shop$", "/shop/"], disallow: "/" });
  for (const file of ["favicon.svg", "icon-32.png", "apple-touch-icon.png"])
    expect(existsSync("public/" + file)).toBe(true);
});
