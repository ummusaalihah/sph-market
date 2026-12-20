import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { Amount, FinancialSummary, type FinancialReport } from "./financial";

it("keeps missing data separate from zero and formats negative margins", () => {
  expect(renderToStaticMarkup(<Amount value={null} currency="NGN" />)).toContain("Unknown");
  expect(renderToStaticMarkup(<Amount value="0.00" currency="NGN" />)).toContain("₦0.00");
  expect(renderToStaticMarkup(<Amount value="-12.50" currency="NGN" percent />)).toContain("-12.50%");
});
it("identifies partial net and missing profit inputs on both screens", () => {
  const report: FinancialReport = {
    as_of: "2026-12-20T10:00:00Z",
    coverage: { NGN: { missing: 1, completed: 1 } },
    currencies: ["NGN"],
    period: {},
    current: {},
    metrics: {},
  };
  for (const key of "orders_created_value verified_cash_received accepted_applied_payments collectible_balances receipts_without_fee_data receipts_with_fee_data provider_fees net_receipts bank_settlements buyer_fees business_fees unassigned_fees completed_refunds rollover_credit unresolved_reconciliation_amounts active_refund_obligations unfulfilled_order_value fully_paid_orders part_paid_orders unpaid_orders pending_orders completed_sales shipping_charged estimated_goods_cost goods_cost freight_cost other_cost gross_profit gross_margin".split(
    " ",
  )) {
    report.metrics[key] = { scope: "period", group: "", unit: "money", title: key, description: key };
    report.period[key] = { NGN: "0.00" };
  }
  report.period.receipts_without_fee_data.NGN = "6300.00";
  report.period.net_receipts.NGN = "77700.00";
  for (const compact of [true, false]) {
    const output = renderToStaticMarkup(
      <FinancialSummary
        compact={compact}
        report={report}
        dates="start_date=2026-12-01&end_date=2026-12-20"
      />,
    );
    expect(output).toContain("partial total");
    expect(output).toContain("₦77,700.00");
    expect(output).toContain("₦6,300.00");
    expect(output).toContain("Manage order costs");
  }
});
