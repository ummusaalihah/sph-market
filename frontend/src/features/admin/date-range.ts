export type RangePreset = "today" | "seven" | "thirty" | "month" | "custom";
export interface DateRange { start: string; end: string }
export interface ActivityDay { date: string; orders_created: number; verified_receipts: number; accepted_payments: number }

function lagosToday(now: Date): string {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Lagos", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(now);
  const value = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return `${value.year}-${value.month}-${value.day}`;
}

export function presetRange(preset: Exclude<RangePreset, "custom">, now = new Date()): DateRange {
  const end = lagosToday(now);
  const [year, month, day] = end.split("-").map(Number);
  const startDate = new Date(Date.UTC(year, month - 1, day));
  if (preset === "seven") startDate.setUTCDate(startDate.getUTCDate() - 6);
  if (preset === "thirty") startDate.setUTCDate(startDate.getUTCDate() - 29);
  if (preset === "month") startDate.setUTCDate(1);
  return { start: startDate.toISOString().slice(0, 10), end };
}

export function lagosDateTimeToIso(value: string): string {
  return new Date(value + "+01:00").toISOString();
}

export function isoToLagosDateTime(value: string | null | undefined): string {
  if (!value) return "";
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: "Africa/Lagos", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date(value));
  const fields = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return `${fields.year}-${fields.month}-${fields.day}T${fields.hour}:${fields.minute}`;
}

export function activityBuckets(days: ActivityDay[], maximum = 31) {
  const width = Math.max(1, Math.ceil(days.length / maximum));
  const result: { label: string; orders: number; receipts: number; accepted: number }[] = [];
  for (let start = 0; start < days.length; start += width) {
    const group = days.slice(start, start + width);
    result.push({ label: group.length === 1 ? group[0].date : `${group[0].date} to ${group[group.length - 1].date}`, orders: group.reduce((sum, day) => sum + day.orders_created, 0), receipts: group.reduce((sum, day) => sum + day.verified_receipts, 0), accepted: group.reduce((sum, day) => sum + day.accepted_payments, 0) });
  }
  return result;
}
