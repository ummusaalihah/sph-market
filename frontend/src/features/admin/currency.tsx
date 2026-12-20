"use client";
import Link from "next/link";
import { useState } from "react";
import { DateText, Money, useAllowed, useResource } from "./shared";
export interface Currency {
  currency_code: string;
  update_mode: string;
  revision: number;
  max_age_minutes?: number;
  rate: string | null;
  provider: string | null;
  observed_at: string | null;
  source: string | null;
  status: string;
  affected: number;
  last_success_at: string | null;
  next_refresh_at: string | null;
  last_error: string | null;
}
export function RateAttribution() {
  return (
    <a
      className="text-xs text-muted underline"
      href="https://www.exchangerate-api.com"
      target="_blank"
      rel="noopener noreferrer"
    >
      Rates By Exchange Rate API
    </a>
  );
}
export function currencyName(code: string) {
  try {
    return new Intl.DisplayNames(["en"], { type: "currency" }).of(code) ?? code;
  } catch {
    return code;
  }
}
export function converted(value: string, rate: string) {
  if (!/^\d{1,12}(\.\d{1,2})?$/.test(value) || !/^\d{1,12}(\.\d{1,8})?$/.test(rate)) return null;
  function units(s: string, places: number) {
    const [whole, fraction = ""] = s.split(".");
    return BigInt(whole + fraction.padEnd(places, "0"));
  }
  const cents = (units(value, 2) * units(rate, 8) + BigInt(50000000)) / BigInt(100000000);
  return String(cents / BigInt(100)) + "." + String(cents % BigInt(100)).padStart(2, "0");
}
export function CurrencyField({
  value,
  cost,
  change,
}: {
  value: string;
  cost: string;
  change: (value: string) => void;
}) {
  const read = useAllowed("exchange_rates.read"),
    edit = useAllowed("exchange_rates.update");
  const query = useResource<Currency[]>(["currencies"], read ? "/admin/currencies" : null),
    [search, set] = useState("");
  const rows = query.data ?? [],
    row = rows.find((r) => r.currency_code === value);
  const codes = [
    "NGN",
    ...rows.filter((r) => r.rate && r.currency_code !== "NGN").map((r) => r.currency_code),
  ];
  const rate = value === "NGN" ? "1" : row?.rate,
    amount = rate ? converted(cost, rate) : null;
  return (
    <section className="space-y-2 text-sm">
      <label className="block font-semibold">
        Find currency
        <input
          type="search"
          className="mt-1 block w-full rounded border p-2"
          value={search}
          onChange={(e) => set(e.target.value)}
          placeholder="Search code or name"
        />
      </label>
      <label className="block font-semibold">
        Supplier currency
        <select
          className="mt-1 block w-full rounded border p-2"
          name="supplier_currency"
          value={value}
          onChange={(e) => change(e.target.value)}
        >
          <option value="">Select a currency</option>
          {value && !codes.includes(value) && (
            <option disabled value={value}>
              {value} · Saved selection · rate unavailable
            </option>
          )}
          {codes
            .filter(
              (code) =>
                code === value ||
                (code + " " + currencyName(code)).toLowerCase().includes(search.trim().toLowerCase()),
            )
            .map((code) => (
              <option value={code} key={code}>
                {code} · {currencyName(code)}
              </option>
            ))}
        </select>
      </label>
      {query.isError && (
        <button className="underline" onClick={() => void query.refetch()}>
          Retry currencies
        </button>
      )}
      {!read && <p>Exchange rate access is required to browse foreign currencies.</p>}
      {value && (
        <>
          <p>
            {rate ? "1 " + value + " = ₦" + rate : "Missing rate"} ·{" "}
            {value === "NGN" ? "NGN unity" : row?.status} {row?.source}{" "}
            {row?.observed_at && <DateText value={row.observed_at} />}
          </p>
          {row?.source === "ExchangeRate-API" && <RateAttribution />}
          {amount && (
            <p>
              Converted cost <Money value={amount} />
            </p>
          )}
          {read && edit && value !== "NGN" && (
            <Link
              target="_blank"
              className="underline"
              href={"/pricing?currency=" + encodeURIComponent(value)}
            >
              Edit global rate · {row?.affected ?? 0} calculated offers
            </Link>
          )}
        </>
      )}
    </section>
  );
}
