import { describe, expect, it } from "vitest";
import { activityBuckets, isoToLagosDateTime, lagosDateTimeToIso, presetRange } from "./date-range";

describe("dashboard Lagos date presets", () => {
  const now = new Date("2026-12-15T23:30:00Z");
  it("uses the Lagos calendar day across UTC midnight", () => {
    expect(presetRange("today", now)).toEqual({ start: "2026-12-16", end: "2026-12-16" });
    expect(presetRange("seven", now)).toEqual({ start: "2026-12-10", end: "2026-12-16" });
    expect(presetRange("month", now)).toEqual({ start: "2026-12-01", end: "2026-12-16" });
  });
  it("converts procurement form times independently of the browser timezone", () => {
    expect(lagosDateTimeToIso("2026-12-16T18:30")).toBe("2026-12-16T17:30:00.000Z");
    expect(isoToLagosDateTime("2026-12-16T17:30:00Z")).toBe("2026-12-16T18:30");
  });
  it("groups all reported days without losing order or payment counts", () => {
    const days = Array.from({ length: 35 }, (_, index) => ({ date: `day-${index}`, orders_created: 1, verified_receipts: index % 2, accepted_payments: 2 }));
    const buckets = activityBuckets(days, 31);
    expect(buckets).toHaveLength(18);
    expect(buckets.reduce((sum, row) => sum + row.orders, 0)).toBe(35);
    expect(buckets.reduce((sum, row) => sum + row.accepted, 0)).toBe(70);
  });
});
