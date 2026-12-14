import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { canCompleteRollover, canRequestRefund, rolloverAcceptance } from "./contracts";
import { MetricSection, reportDates, validDateRange } from "./reports";
import { canRetryNotification } from "./notifications";
import { canManageStaff } from "./staff";
import type { CurrentUser } from "@/features/auth/types";

describe("remaining admin contracts", () => {
  it("offers refunds only at the matching order resolution state", () => {
    expect(canRequestRefund("cancelled", "cancellation")).toBe(true);
    expect(canRequestRefund("confirmed", "cancellation")).toBe(false);
    expect(canRequestRefund("awaiting_moq_resolution", "moq_failure")).toBe(true);
    expect(canRequestRefund("cancelled", "moq_failure")).toBe(false);
  });
  it("requires customer consent fingerprint and an accepted proposal before completion", () => {
    const fingerprint = "a".repeat(64);
    expect(rolloverAcceptance("r".repeat(32), "+2348000000000", { status: "pending", proposal_fingerprint: fingerprint })).toEqual({ source_reference: "r".repeat(32), phone_number: "+2348000000000", proposal_fingerprint: fingerprint });
    expect(() => rolloverAcceptance("ref", "phone", { status: "accepted", proposal_fingerprint: fingerprint })).toThrow();
    expect(() => rolloverAcceptance("ref", "phone", { status: "pending", proposal_fingerprint: "bad" })).toThrow();
    expect(canCompleteRollover("accepted")).toBe(true);
    expect(canCompleteRollover("pending")).toBe(false);
  });
  it("separates financial metrics and validates Lagos calendar date filters", () => {
    expect(validDateRange("2026-12-01", "2026-12-14")).toBe(true);
    expect(validDateRange("2026-12-14", "2026-12-01")).toBe(false);
    expect(reportDates("2026-12-01", "2026-12-14").toString()).toBe("start_date=2026-12-01&end_date=2026-12-14");
    const period = renderToStaticMarkup(<MetricSection title="Period activity" metrics={{ verified_cash_received: { NGN: "1250.50" }, rollover_credit: { NGN: "200.00" } }} />);
    const current = renderToStaticMarkup(<MetricSection title="Current outstanding balances" metrics={{ active_refund_obligations: { NGN: "150.00" } }} />);
    expect(period).toContain("Period activity"); expect(period).toContain("verified cash received"); expect(period).toContain("rollover credit");
    expect(current).toContain("Current outstanding balances"); expect(current).toContain("active refund obligations");
  });
  it("retries only safe failed notifications", () => {
    const failed = { status: "failed", requires_review: false, attempt_count: 1, last_error: "provider_error" };
    expect(canRetryNotification(failed as Parameters<typeof canRetryNotification>[0])).toBe(true);
    expect(canRetryNotification({ ...failed, requires_review: true } as Parameters<typeof canRetryNotification>[0])).toBe(false);
    expect(canRetryNotification({ ...failed, last_error: "manual_followup" } as Parameters<typeof canRetryNotification>[0])).toBe(false);
    expect(canRetryNotification({ ...failed, attempt_count: 5 } as Parameters<typeof canRetryNotification>[0])).toBe(false);
  });
  it("protects owner accounts from staff mutations", () => {
    expect(canManageStaff({ role: "owner" } as CurrentUser)).toBe(false);
    expect(canManageStaff({ role: "worker" } as CurrentUser)).toBe(true);
  });
});
