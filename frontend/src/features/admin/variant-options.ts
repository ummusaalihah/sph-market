import { suggestSlug } from "./contracts";
import type { Variant } from "./product-types";
export type Proposal = Pick<Variant, "name" | "sku" | "attributes">;
export function suggestSku(slug: string, name: string, used: string[]) {
  const prefix = (
    suggestSlug(slug).slice(0, 28).replace(/-+$/, "") +
    "-" +
    (suggestSlug(name) || "standard").slice(0, 44)
  ).toUpperCase();
  const taken = new Set(used.map((s) => s.toUpperCase()));
  let sku = prefix;
  for (let n = 2; taken.has(sku); n++) sku = prefix + "-" + n;
  return sku;
}
function parts(value: string) {
  const values = value
    .split(/[,\n]/)
    .map((x) => x.trim())
    .filter(Boolean);
  return values.length ? values : [""];
}
export function combinations(slug: string, colors: string, sizes: string, existing: Proposal[]) {
  const rows: Proposal[] = [];
  for (const color of parts(colors))
    for (const size of parts(sizes)) {
      const name = [color, size].filter(Boolean).join(" / ");
      const attributes: Record<string, string> = {};
      if (color) attributes.color = color.toLowerCase();
      if (size) attributes.size = size.toLowerCase();
      const all = [...existing, ...rows];
      if (
        !name ||
        all.some(
          (row) =>
            row.attributes.color === attributes.color &&
            row.attributes.size === attributes.size &&
            Object.keys(row.attributes).length === Object.keys(attributes).length,
        )
      )
        continue;
      rows.push({
        name,
        attributes,
        sku: suggestSku(
          slug,
          name,
          all.map((row) => row.sku),
        ),
      });
    }
  return rows;
}
