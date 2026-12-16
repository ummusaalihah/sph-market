import { expect, it } from "vitest";
import { estimatedCartTotal, type CartLine } from "./contracts";

it("adds estimated cart lines in kobo without floating point loss", () => {
  const line = { offerId: "one", quantity: 3, unitPrice: "0.10", unitShippingFee: "0.20" } as CartLine;
  expect(estimatedCartTotal([line, { ...line, offerId: "two", quantity: 2 }])).toBe("1.50");
});
