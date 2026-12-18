import { describe, expect, it } from "vitest";
import { reportDates, validDateRange } from "./reports";

describe("report date controls", () => {
  it("accepts only the backend's 1 to 366 day date range", () => {
    expect(validDateRange("2026-12-14", "2026-12-14")).toBe(true);
    expect(validDateRange("2026-01-01", "2027-01-02")).toBe(false);
    expect(validDateRange("", "2026-12-14")).toBe(false);
    expect(validDateRange("2026-12-15", "2026-12-14")).toBe(false);
  });

  it("sends inclusive Lagos calendar dates to the report API", () => {
    expect(reportDates("2026-12-01", "2026-12-14").toString()).toBe("start_date=2026-12-01&end_date=2026-12-14");
  });
});
