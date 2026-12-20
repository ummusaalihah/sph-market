"use client";

import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card } from "@/components/ui/card";
import { type Currency, currencyName, RateAttribution } from "./currency";
import {
  DateText,
  ErrorNotice,
  FormField,
  QueryPanel,
  Status,
  useAdminMutation,
  useAllowed,
  useResource,
} from "./shared";

type Sample = {
  source: string;
  rate: string;
  observed_at: string;
  next_update: string | null;
  stale: boolean;
  max_age_minutes: number;
};
const validCode = (code: string) => /^[A-Z]{3}$/.test(code) && code !== "NGN";
const displayRate = (rate: string) =>
  rate.includes(".") ? rate.replace(/0+$/, "").replace(/\.$/, "") : rate;

export function CurrencyRates() {
  const linked = useSearchParams().get("currency")?.toUpperCase() ?? "";
  const canEdit = useAllowed("exchange_rates.update");
  const currencies = useResource<Currency[]>(["currencies"], "/admin/currencies");
  const [editing, edit] = useState<string | null>(validCode(linked) ? linked : null);
  const [message, report] = useState("");
  function open(code: string) {
    report("");
    edit(code);
  }
  return (
    <Card className="min-w-0 space-y-4 p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-lg font-semibold">Currency rates</h3>
          <p className="text-sm text-muted">
            Naira per unit of supplier currency. Only calculated offers are affected.
          </p>
        </div>
        {canEdit && (
          <Button disabled={!currencies.data} onClick={() => open("")}>
            Add currency
          </Button>
        )}
      </div>
      {message && (
        <p role="status" className="rounded-lg bg-green-50 p-3 text-sm text-green-900">
          {message}
        </p>
      )}
      <QueryPanel
        query={currencies}
        empty="No currencies yet. Add a currency to enter a manual rate or test automatic updates."
      >
        {(rows) => (
          <table className="w-full table-fixed text-left text-sm" aria-label="Current exchange rates">
            <thead className="bg-canvas text-xs text-muted">
              <tr>
                <th className="w-[32%] rounded-l-lg px-2 py-3 lg:w-[22%]">Currency</th>
                <th className="px-2 text-right">Rate (₦)</th>
                <th className="hidden pl-5 sm:table-cell">Mode / source</th>
                <th className="hidden px-2 lg:table-cell">Observed · Lagos</th>
                <th className="hidden w-20 text-right md:table-cell">Offers</th>
                {canEdit && (
                  <th className="w-[4.75rem] rounded-r-lg pr-2 text-right">
                    <span className="sr-only">Actions</span>
                  </th>
                )}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.currency_code} className="border-b border-line last:border-0 hover:bg-slate-50">
                  <th scope="row" className="break-words px-2 py-4 font-semibold">
                    {row.currency_code}
                    <span className="block text-xs font-normal text-muted">
                      {currencyName(row.currency_code)}
                    </span>
                    <span className="block text-xs font-normal capitalize sm:hidden">{row.update_mode}</span>
                  </th>
                  <td className="break-words px-2 py-3 text-right tabular-nums">
                    <strong>{row.rate ? displayRate(row.rate) : "—"}</strong>
                    <div className="mt-1">
                      <Status value={row.status} />
                    </div>
                  </td>
                  <td className="hidden break-words pl-5 sm:table-cell">
                    <span className="capitalize">{row.update_mode}</span>
                    <span className="block text-xs text-muted">{row.source || "—"}</span>
                    {row.last_error && <span className="text-xs text-red-700">Refresh failed</span>}
                  </td>
                  <td className="hidden px-2 text-xs lg:table-cell">
                    <DateText value={row.observed_at} />
                  </td>
                  <td className="hidden text-right tabular-nums md:table-cell">{row.affected}</td>
                  {canEdit && (
                    <td className="text-right">
                      <Button
                        variant="outline"
                        aria-label={"Edit " + row.currency_code + " rate"}
                        className="px-3"
                        onClick={() => open(row.currency_code)}
                      >
                        Edit
                      </Button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </QueryPanel>
      <div className="flex flex-wrap justify-between gap-2 text-xs text-muted">
        <span>Automatic quotes update daily and must pass the maximum age check.</span>
        <RateAttribution />
      </div>
      {canEdit && editing !== null && currencies.data && (
        <RateEditor
          initial={editing}
          rows={currencies.data}
          close={(message = "") => {
            report(message);
            edit(null);
          }}
        />
      )}
    </Card>
  );
}

function RateEditor({
  initial,
  rows,
  close,
}: {
  initial: string;
  rows: Currency[];
  close: (message?: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [code, setCode] = useState(initial);
  const row = rows.find((r) => r.currency_code === code);
  const [rate, setRate] = useState(row?.rate ? displayRate(row.rate) : "");
  const [source, setSource] = useState(row?.update_mode === "manual" ? (row.source ?? "") : "");
  const [sample, setSample] = useState<Sample | null>(null);
  const action = useAdminMutation();
  const valid = validCode(code);
  const automatic = row?.update_mode === "automatic";
  const impact = (row?.affected ?? 0) + " calculated offers";
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  function changeCode(raw: string) {
    const next = raw.toUpperCase().trim();
    const existing = rows.find((r) => r.currency_code === next);
    setCode(next);
    setRate(existing?.rate ? displayRate(existing.rate) : "");
    setSource(existing?.update_mode === "manual" ? (existing.source ?? "") : "");
    setSample(null);
    action.clearError();
  }
  async function manual(event: React.FormEvent) {
    event.preventDefault();
    if (!valid || !source.trim() || !/^(?=.*[1-9])\d{1,12}(\.\d{1,8})?$/.test(rate.trim())) return;
    const result = await action.execute({
      method: "POST",
      path: "/admin/exchange-rates/manual",
      body: { base_currency: code, rate: rate.trim(), source: source.trim() },
      confirm:
        "Set 1 " +
        code +
        " = ₦" +
        rate +
        " globally and recalculate " +
        impact +
        " under existing approval rules? Automatic refresh will stop.",
    });
    if (result) close(code + " saved at ₦" + rate + ". Manual mode is active.");
  }
  async function check() {
    setSample(null);
    const result = await action.execute<Sample>({
      method: "POST",
      path: "/admin/currencies/" + code + "/test",
    });
    if (result) setSample(result);
  }
  async function refresh() {
    const result = await action.execute<{ rate: string }>({
      method: "POST",
      path: "/admin/currencies/" + code + "/refresh" + (automatic ? "" : "?activate=true"),
      confirm:
        "Use " +
        (row?.provider ?? sample?.source) +
        " for " +
        code +
        " and recalculate " +
        impact +
        " under existing approval rules?",
    });
    if (result) close(code + " is using automatic updates at ₦" + displayRate(result.rate) + ".");
  }
  return (
    <dialog
      ref={dialog}
      aria-labelledby="fx-title"
      onCancel={(event) => {
        event.preventDefault();
        if (!action.pending) close();
      }}
      className="m-auto max-h-[90dvh] w-[min(94vw,34rem)] overflow-y-auto rounded-2xl bg-surface p-5 text-ink shadow-xl backdrop:bg-black/40 sm:p-6"
    >
      <div className="flex items-center justify-between gap-3">
        <h3 id="fx-title" className="text-xl font-bold">
          {initial ? "Edit " + initial + " rate" : "Add currency"}
        </h3>
        <Button variant="ghost" disabled={action.pending} onClick={() => close()}>
          Close
        </Button>
      </div>
      <form onSubmit={manual} className="mt-3 space-y-4">
        <fieldset className="space-y-3" disabled={action.pending}>
          {!initial && (
            <FormField label="Base currency">
              <Input
                required
                pattern="[A-Z]{3}"
                maxLength={3}
                placeholder="USD"
                value={code}
                onChange={(e) => changeCode(e.target.value)}
              />
            </FormField>
          )}
          {code === "NGN" && <p role="alert">NGN always equals 1. Choose a foreign currency.</p>}
          {valid && (
            <div className="rounded-lg bg-canvas p-3 text-sm">
              <strong>
                {currencyName(code)} ·{" "}
                {row?.rate ? "1 " + code + " = ₦" + displayRate(row.rate) : "No active rate"}
              </strong>
              <p>
                {impact} · {row ? row.update_mode + " mode · revision " + row.revision : "New currency"}
              </p>
              {row?.observed_at && (
                <p className="text-xs text-muted">
                  {row.source} · <DateText value={row.observed_at} /> Lagos
                </p>
              )}
            </div>
          )}
          <h4 className="font-semibold">Manual rate</h4>
          <div className="grid gap-3 sm:grid-cols-2">
            <FormField label="Rate to NGN">
              <Input
                required
                inputMode="decimal"
                pattern="(?=.*[1-9])[0-9]{1,12}([.][0-9]{1,8})?"
                title="Enter a positive rate with up to 8 decimal places"
                value={rate}
                onChange={(e) => setRate(e.target.value)}
              />
            </FormField>
            <FormField label="Source">
              <Input
                required
                maxLength={100}
                placeholder="Supplier quote"
                value={source}
                onChange={(e) => setSource(e.target.value)}
              />
            </FormField>
          </div>
          <p className="text-xs text-muted">
            Saving a manual rate stops automatic updates for this currency.
          </p>
          <Button type="submit" disabled={!valid || !source.trim() || !rate.trim()}>
            Save manual rate
          </Button>
        </fieldset>
      </form>
      {valid && (
        <section className="mt-5 space-y-3 border-t border-line pt-4 text-sm">
          <h4 className="font-semibold">Automatic updates</h4>
          {row && !row.provider ? (
            <p>No provider for this currency. Check the server FX configuration or use a manual rate.</p>
          ) : (
            <>
              <p>
                {row?.provider ?? sample?.source ?? "ExchangeRate-API"} · Daily feed
                {row?.max_age_minutes ? " · Maximum age " + row.max_age_minutes + " minutes" : ""}. Older
                quotes cannot be applied.
              </p>
              {row?.last_success_at && (
                <p>
                  Last success · <DateText value={row.last_success_at} />
                </p>
              )}
              {automatic && row?.next_refresh_at && (
                <p>
                  Next refresh · <DateText value={row.next_refresh_at} />
                </p>
              )}
              {row?.last_error && !sample && <p className="text-red-700">{row.last_error}</p>}
              <div className="flex flex-wrap gap-2">
                <Button disabled={action.pending} variant="outline" onClick={check}>
                  Test connection
                </Button>
                {(row?.provider || sample) && (
                  <Button disabled={action.pending || !!sample?.stale} onClick={refresh}>
                    {automatic ? "Refresh now" : "Enable automatic"}
                  </Button>
                )}
              </div>
              {sample && (
                <p role="status" className="rounded-lg bg-canvas p-3">
                  1 {code} = ₦{sample.rate} · <DateText value={sample.observed_at} /> Lagos.{" "}
                  {sample.stale ? "Too old for the " + sample.max_age_minutes + "-minute limit. " : ""}No
                  changes made.{" "}
                  {sample.next_update && (
                    <>
                      Next provider update · <DateText value={sample.next_update} /> Lagos
                    </>
                  )}
                </p>
              )}
              <RateAttribution />
            </>
          )}
        </section>
      )}
      <div className="mt-3">
        <ErrorNotice error={action.error} />
      </div>
    </dialog>
  );
}
