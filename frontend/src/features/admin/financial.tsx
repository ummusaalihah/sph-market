"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  DateText,
  ErrorNotice,
  FormField,
  Money,
  QueryPanel,
  useAdminMutation,
  useAllowed,
  useResource,
} from "./shared";

type Values = Record<string, string | null>;
type Measure = {
  title: string;
  description: string;
  group: string;
  scope: "period" | "current";
  unit: "percent" | "money";
};
export type FinancialReport = {
  period: Record<string, Values>;
  current: Record<string, Values>;
  metrics: Record<string, Measure>;
  as_of: string;
  currencies: string[];
  coverage: Record<string, { missing: number; completed: number }>;
};
type Cost = { goods: string; freight: string; other: string; version: number };
type Row = {
  id: string;
  order: string;
  reference: string | null;
  combined?: boolean;
  date: string;
  status: string;
  currency: string;
  amount: string | null;
  balance?: string;
  sale?: string;
  costs?: Cost | null;
};
type Detail = { items: Row[]; total: number; offset: number; limit: number; value: Values };

export function Amount({
  value,
  currency,
  percent = false,
}: {
  value?: string | null;
  currency: string;
  percent?: boolean;
}) {
  if (value == null) return <span className="text-muted">Unknown</span>;
  return percent ? <>{value}%</> : <Money value={value} currency={currency} />;
}

function CostEditor({ row, close }: { row: Row; close: () => void }) {
  const action = useAdminMutation();
  const [saved, save] = useState(false);
  return (
    <form
      className="mt-3 space-y-3 rounded-lg border border-line bg-canvas p-3"
      onSubmit={async (e) => {
        e.preventDefault();
        const values = new FormData(e.currentTarget);
        const result = await action.execute({
          path: "/admin/reports/financial/orders/" + row.id + "/costs",
          method: "PATCH",
          body: {
            currency: row.currency,
            version: row.costs?.version ?? 0,
            goods: values.get("goods"),
            freight: values.get("freight"),
            other: values.get("other"),
          },
        });
        if (result) save(true);
      }}
    >
      <p className="text-sm font-semibold">Actual costs for this entire order · {row.currency}</p>
      <p className="text-xs text-muted">
        Enter the actual amounts paid. Use 0 for no expense. Exclude customer charges and payment fees.
      </p>
      <fieldset disabled={saved || action.pending} className="grid min-w-0 gap-2 sm:grid-cols-3">
        {(["goods", "freight", "other"] as const).map((k, i) => (
          <FormField key={k} label={["Goods", "International freight", "Other direct costs"][i]}>
            <Input
              name={k}
              required
              type="number"
              inputMode="decimal"
              step=".01"
              min="0"
              max="999999999999.99"
              defaultValue={row.costs?.[k]}
            />
          </FormField>
        ))}
      </fieldset>
      <ErrorNotice error={action.error} />
      {saved ? <p role="status">Costs saved. Profit figures updated.</p> : null}
      <div className="flex gap-2">
        {!saved && (
          <Button type="submit" disabled={action.pending}>
            Save actual costs
          </Button>
        )}
        <Button variant="outline" type="button" disabled={action.pending} onClick={close}>
          {saved ? "Done" : "Cancel"}
        </Button>
      </div>
    </form>
  );
}

function SourceRecords({
  report,
  metric,
  currency,
  dates,
  close,
}: {
  report: FinancialReport;
  metric: string;
  currency: string;
  dates: string;
  close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [offset, page] = useState(0),
    [editing, edit] = useState<string | null>(null);
  const definition = report.metrics[metric];
  const canOpen = useAllowed("orders.read");
  const query = useResource<Detail>(
    ["financial-sources", dates, metric, currency, offset],
    "/admin/reports/financial?" + dates + "&metric=" + metric + "&currency=" + currency + "&offset=" + offset,
  );
  useEffect(() => {
    const el = dialog.current;
    el?.showModal();
    return () => el?.close();
  }, []);
  const range = new URLSearchParams(dates);
  return (
    <dialog
      ref={dialog}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      aria-labelledby="financial-title"
      className="m-auto max-h-[90dvh] w-[min(46rem,94vw)] rounded-2xl bg-white p-0 text-ink shadow-xl backdrop:bg-slate-950/45"
    >
      <div className="sticky top-0 z-10 flex items-start justify-between gap-4 border-b border-line bg-white p-5">
        <div className="min-w-0">
          <p className="text-xs text-muted">
            {definition.scope === "current"
              ? "Current balance"
              : range.get("start_date") + " – " + range.get("end_date") + " · WAT"}
          </p>
          <h3 id="financial-title" className="mt-1 text-lg font-bold">
            {definition.title}
          </h3>
          <strong className="break-words text-2xl tabular-nums">
            <Amount
              value={query.data ? query.data.value[currency] : report[definition.scope][metric][currency]}
              currency={currency}
              percent={definition.unit === "percent"}
            />
          </strong>
          <p className="mt-1 text-sm text-muted">{definition.description}</p>
        </div>
        <button className="rounded-lg border p-2" aria-label="Close details" onClick={close}>
          <X size={18} />
        </button>
      </div>
      <div className="p-4">
        <QueryPanel query={query} empty="No contributing records.">
          {(data) => (
            <>
              <p className="mb-3 text-xs text-muted">
                {offset + 1}–{offset + data.items.length} of {data.total} records ·{" "}
                {definition.scope === "current" ? "Date created" : "Activity date"}
              </p>
              <div className="divide-y divide-line">
                {data.items.map((r, i) => (
                  <div key={r.order + (r.reference ?? "") + i} className="py-3 text-sm">
                    <div className="flex flex-wrap justify-between gap-2">
                      <div className="min-w-0">
                        <p className="text-xs text-muted">
                          <DateText value={r.date} /> · WAT
                        </p>
                        {r.reference && <p className="mt-1 break-all font-medium">{r.reference}</p>}
                        {r.combined ? (
                          <span className="text-xs text-muted">Combined payment · shown once</span>
                        ) : (
                          <p className="break-all text-xs">
                            {canOpen ? (
                              <Link href={"/orders?id=" + r.id} className="text-brand underline">
                                Order {r.order}
                              </Link>
                            ) : (
                              "Order " + r.order
                            )}{" "}
                            · {r.status.replaceAll("_", " ")}
                          </p>
                        )}
                      </div>
                      <div className="text-right">
                        <strong className="tabular-nums">
                          <Amount
                            value={r.amount}
                            currency={currency}
                            percent={definition.unit === "percent"}
                          />
                        </strong>
                        {r.balance != null && (
                          <p className="text-xs">
                            Still due <Amount value={r.balance} currency={currency} />
                          </p>
                        )}
                      </div>
                    </div>
                    {r.sale != null && (
                      <>
                        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                          <span>
                            Sale <Money value={r.sale} currency={currency} /> ·{" "}
                            {r.costs ? "Costs recorded" : "Costs missing"}
                          </span>
                          <button
                            className="rounded-lg border bg-white p-2 font-semibold text-brand"
                            onClick={() => edit(r.id)}
                          >
                            {r.costs ? "View or edit costs" : "Enter actual costs"}
                          </button>
                        </div>
                        {editing === r.id && <CostEditor row={r} close={() => edit(null)} />}
                      </>
                    )}
                  </div>
                ))}
              </div>
              {data.total > data.limit && (
                <div className="flex justify-between">
                  <Button variant="outline" disabled={!offset} onClick={() => page(offset - data.limit)}>
                    Previous
                  </Button>
                  <Button
                    variant="outline"
                    disabled={offset + data.limit >= data.total}
                    onClick={() => page(offset + data.limit)}
                  >
                    Next
                  </Button>
                </div>
              )}
            </>
          )}
        </QueryPanel>
      </div>
    </dialog>
  );
}

export function FinancialSummary({
  report,
  dates,
  compact = false,
}: {
  report: FinancialReport;
  dates: string;
  compact?: boolean;
}) {
  const [selected, set] = useState(""),
    [metric, open] = useState("");
  if (!report.metrics || !report.currencies?.length)
    return (
      <Card role="alert">
        Financial details are unavailable. Refresh after the reporting service updates.
      </Card>
    );
  const currency = report.currencies.includes(selected) ? selected : report.currencies[0];
  const coverage = report.coverage[currency];
  const value = (key: string) => report[report.metrics[key].scope][key]?.[currency];
  const partial = Number(value("receipts_without_fee_data")) > 0;
  const amount = (key: string) => (
    <Amount value={value(key)} currency={currency} percent={report.metrics[key].unit === "percent"} />
  );
  function tile(key: string) {
    const d = report.metrics[key];
    return (
      <button
        key={key}
        onClick={() => open(key)}
        className="group min-w-0 rounded-xl border border-line bg-white p-4 text-left hover:border-brand focus-visible:outline-brand"
      >
        <span className="flex items-start justify-between gap-1 text-sm font-medium text-muted">
          {d.title}
          <ArrowUpRight size={16} className="shrink-0 text-brand" />
        </span>
        <strong className="mt-1 block break-words text-xl tabular-nums">{amount(key)}</strong>
        <span className="mt-1 block text-xs leading-relaxed text-muted">
          {d.scope === "current" ? "Now" : "Selected dates"} ·{" "}
          {key === "orders_created_value"
            ? "Includes unpaid orders"
            : key === "accepted_applied_payments"
              ? "Excludes buyer fees"
              : key === "verified_cash_received"
                ? "Gross, including buyer fees"
                : key === "collectible_balances"
                  ? "Confirmed orders only"
                  : key === "gross_profit"
                    ? "Before processing fees and tax"
                    : d.description}
        </span>
      </button>
    );
  }
  function line(key: string, label?: string) {
    const d = report.metrics[key];
    const body = (
      <>
        <span className="min-w-0 flex-1 basis-44">
          <span className="block font-medium">{label ?? d.title}</span>
          {!compact && (
            <span className="mt-0.5 block max-w-xl text-xs leading-relaxed text-muted">{d.description}</span>
          )}
        </span>
        <span className="ml-auto flex max-w-full items-center gap-2 break-words text-right font-semibold tabular-nums">
          {amount(key)}
          {key !== "bank_settlements" && <ArrowUpRight className="shrink-0 text-brand" size={15} />}
        </span>
      </>
    );
    const style =
      "flex w-full flex-wrap items-center justify-between gap-x-5 gap-y-1 rounded-lg px-2 py-3 text-left text-sm " +
      (key === "net_receipts" || key === "gross_profit" ? "bg-teal-50 text-teal-950" : "");
    return key === "bank_settlements" ? (
      <div key={key} className={style}>
        {body}
      </div>
    ) : (
      <button key={key} className={style + " hover:bg-blue-50"} onClick={() => open(key)}>
        {body}
      </button>
    );
  }
  const section = (title: string, keys: string[], note?: string) => (
    <Card className="min-w-0 p-4">
      <h3 className="px-2 font-bold">{title}</h3>
      {note && <p className="mt-1 px-2 text-xs text-muted">{note}</p>}
      <div className="mt-2 divide-y divide-line">{keys.map((k) => line(k))}</div>
    </Card>
  );
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">{compact ? "Financial overview" : "Sales and payments"}</h3>
        <div className="flex flex-wrap items-center gap-3 text-sm">
          {report.currencies.length > 1 && (
            <select
              aria-label="Report currency"
              className="rounded-lg border p-2"
              value={currency}
              onChange={(e) => set(e.target.value)}
            >
              {report.currencies.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          )}
          {compact ? (
            <Link className="font-semibold text-brand" href={"/reports?" + dates + "&tab=Financial"}>
              Full financial report →
            </Link>
          ) : (
            <span className="text-xs text-muted">Select an amount to see its records</span>
          )}
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
          "orders_created_value",
          "verified_cash_received",
          "accepted_applied_payments",
          "collectible_balances",
        ].map(tile)}
      </div>
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <Card className="min-w-0 p-4">
          <h3 className="px-2 font-bold">Payment breakdown</h3>
          <p className="mt-1 px-2 text-xs text-muted">
            Selected dates · before refunds · bank deposits unverified
          </p>
          <div className="mt-2 divide-y divide-line">
            {line("verified_cash_received", "Gross payments")}
            {line("receipts_without_fee_data", "Less payments with unknown fees")}
            {line("receipts_with_fee_data")}
            {line("provider_fees", "Less known processing fees")}
            {line("net_receipts", partial ? "After fees · partial total" : "After processing fees")}
          </div>
          {partial && (
            <p role="note" className="mt-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-950">
              Fee data is missing for {amount("receipts_without_fee_data")} already received. The full net
              amount is unknown.
            </p>
          )}
          {!compact && line("bank_settlements")}
        </Card>
        <div className="min-w-0 space-y-4">
          {compact
            ? section(
                "Refunds and balances",
                [
                  "completed_refunds",
                  "active_refund_obligations",
                  "unresolved_reconciliation_amounts",
                  "unfulfilled_order_value",
                ],
                "Refunds paid use the selected dates. Amounts owed and unfulfilled orders are current.",
              )
            : section(
                "Who paid the processing fees?",
                ["buyer_fees", "business_fees", "unassigned_fees"],
                "Selected dates · breakdown of known fees only",
              )}
          {!compact &&
            section(
              "Refunds and transfers",
              ["completed_refunds", "rollover_credit", "unresolved_reconciliation_amounts"],
              "Selected dates",
            )}
        </div>
      </div>
      {!compact &&
        section(
          "Outstanding today",
          [
            "collectible_balances",
            "active_refund_obligations",
            "unfulfilled_order_value",
            "fully_paid_orders",
            "part_paid_orders",
            "unpaid_orders",
            "pending_orders",
          ],
          "All dates · as of " +
            new Intl.DateTimeFormat("en-NG", {
              dateStyle: "medium",
              timeStyle: "short",
              timeZone: "Africa/Lagos",
            }).format(new Date(report.as_of)) +
            " WAT",
        )}
      <Card className="min-w-0 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3 px-2">
          <div>
            <h3 className="font-bold">Completed sales and profitability</h3>
            <p className="mt-1 text-xs text-muted">
              Orders completed in the selected dates · {coverage?.completed ?? 0} completed ·{" "}
              {coverage?.missing ?? 0} missing costs
            </p>
          </div>
          {!!coverage?.completed && (
            <Button variant="outline" onClick={() => open("completed_sales")}>
              Manage order costs
            </Button>
          )}
        </div>
        {coverage?.missing ? (
          <p className="my-2 rounded-lg bg-amber-50 p-3 text-sm text-amber-950">
            Record all direct costs to calculate gross profit and margin. Estimates are excluded.
          </p>
        ) : null}
        <div className="mt-2 divide-y divide-line">
          {(compact
            ? ["completed_sales", "gross_profit", "gross_margin"]
            : [
                "completed_sales",
                "shipping_charged",
                "estimated_goods_cost",
                "goods_cost",
                "freight_cost",
                "other_cost",
                "gross_profit",
                "gross_margin",
              ]
          ).map((k) => line(k))}
        </div>
      </Card>
      {metric && (
        <SourceRecords
          key={metric + currency + dates}
          report={report}
          metric={metric}
          dates={dates}
          currency={currency}
          close={() => open("")}
        />
      )}
    </div>
  );
}
