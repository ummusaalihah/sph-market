import { expect, it } from "vitest";
import { paymentPlan, splitPayment } from "./payment-plan";

const parts = [
  { key: "stock", name: "Stock", minimum: 1000000, maximum: 1000000 },
  { key: "pre", name: "Preorder", minimum: 1000000, maximum: 2000000 },
  { key: "group", name: "Group buy", minimum: 1500000, maximum: 3000000 },
];
it("covers stock and deposits before distributing the remainder to the last kobo", () => {
  expect(splitPayment(parts, 4500000)).toEqual([1000000, 1400000, 2100000]);
  expect(splitPayment(parts, 3500001)).toEqual([1000000, 1000000, 1500001]);
  expect(splitPayment(parts, 3499999)).toBeNull();
  expect(splitPayment(parts, 6000001)).toBeNull();
  expect(paymentPlan(parts, {}, true).total).toBe(6000000);
});
it("validates individual shares even if their total is sufficient", () => {
  const manual = { stock: "10000", pre: "9999", group: "20000" };
  expect(paymentPlan(parts, { manual }).valid).toBe(false);
  expect(paymentPlan(parts, { manual: { ...manual, pre: "10000" } }).total).toBe(4000000);
});
