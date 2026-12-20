"use client";
import { decimal, kobo } from "./journey";
import { MoneyText } from "./ui";

export type Part = { key: string; name: string; minimum: number; maximum: number };
export type Choice = { total?: string; manual?: Record<string, string> };

// Distribute whole kobo using largest remainders. Ties follow the displayed order.
export function splitPayment(parts: Part[], amount: number) {
  const minimum = parts.reduce((n, p) => n + p.minimum, 0);
  const room = parts.reduce((n, p) => n + p.maximum - p.minimum, 0);
  if (!Number.isSafeInteger(amount) || amount < minimum || amount > minimum + room) return null;
  if (!room) return parts.map((p) => p.minimum);
  const numerator = parts.map((p) => BigInt(amount - minimum) * BigInt(p.maximum - p.minimum));
  const shares = parts.map((p, i) => p.minimum + Number(numerator[i] / BigInt(room)));
  const leftover = amount - shares.reduce((n, v) => n + v, 0);
  numerator
    .map((n, i) => ({ i, remainder: Number(n % BigInt(room)) }))
    .sort((a, b) => b.remainder - a.remainder)
    .slice(0, leftover)
    .forEach(({ i }) => shares[i]++);
  return shares;
}

export function paymentPlan(parts: Part[], choice: Choice, full = false) {
  const min = parts.reduce((n, p) => n + p.minimum, 0);
  const max = parts.reduce((n, p) => n + p.maximum, 0);
  const entered = choice.total ?? decimal(full ? max : min);
  const values = choice.manual
    ? parts.map((p) => kobo(choice.manual![p.key] ?? ""))
    : splitPayment(parts, kobo(entered));
  const valid =
    !!values &&
    values.every((n, i) => Number.isSafeInteger(n) && n >= parts[i].minimum && n <= parts[i].maximum);
  const total = valid ? values.reduce((sum, n) => sum + n, 0) : 0;
  const shares = Object.fromEntries(parts.map((p, i) => [p.key, values ? decimal(values[i]) : ""]));
  return { min, max, total, shares, entered, valid: valid && total > 0 && total < 1e14 };
}

export function Breakdown({
  parts,
  choice,
  change,
  full = false,
  disabled = false,
}: {
  parts: Part[];
  choice: Choice;
  change: (next: Choice) => void;
  full?: boolean;
  disabled?: boolean;
}) {
  const { min, max, total, shares, entered, valid } = paymentPlan(parts, choice, full);
  return (
    <fieldset
      disabled={disabled}
      className="min-w-0 space-y-3 rounded-xl border border-teal-900/20 bg-white p-4 text-sm"
    >
      <legend className="px-1 text-base font-bold">One payment for {parts.length} orders</legend>
      {min < max && (
        <>
          {!choice.manual && (
            <>
              <div className="flex flex-wrap gap-2">
                {[
                  [min, "Minimum"],
                  [max, "Full balance"],
                ].map(([n, name]) => (
                  <button
                    type="button"
                    key={name}
                    className="flex-1 rounded-lg border p-2 aria-pressed:border-teal-800 aria-pressed:bg-teal-50"
                    aria-pressed={kobo(entered) === n}
                    onClick={() => change({ total: decimal(Number(n)) })}
                  >
                    {name}{" "}
                    <strong className="block">
                      <MoneyText value={decimal(Number(n))} />
                    </strong>
                  </button>
                ))}
              </div>
              <label className="block font-semibold">
                Pay now (₦)
                <input
                  className="mt-1 block w-full rounded-lg border p-2"
                  type="number"
                  inputMode="decimal"
                  min={decimal(min)}
                  max={decimal(max)}
                  step="0.01"
                  required
                  value={entered}
                  onChange={(e) => change({ total: e.target.value })}
                />
              </label>
              <p className="text-xs">
                After covering the minimums, we split extra money in proportion to the remaining balances.
              </p>
            </>
          )}
          <button
            type="button"
            className="font-semibold underline"
            onClick={() =>
              change(
                choice.manual
                  ? { total: decimal(valid ? total : min) }
                  : {
                      manual: valid
                        ? shares
                        : Object.fromEntries(parts.map((p) => [p.key, decimal(p.minimum)])),
                    },
              )
            }
          >
            {choice.manual ? "Split automatically" : "Edit amounts by order"}
          </button>
        </>
      )}
      {parts.map((p) => (
        <div key={p.key} className="flex flex-wrap items-center justify-between gap-2 border-t pt-2">
          <div className="min-w-0 flex-1 basis-36 break-words">
            {p.name}
            <span className="block text-xs text-stone-600">
              {p.minimum === p.maximum ? (
                "Full payment required"
              ) : (
                <>
                  Minimum <MoneyText value={decimal(p.minimum)} /> · Up to{" "}
                  <MoneyText value={decimal(p.maximum)} />
                </>
              )}
            </span>
          </div>
          {choice.manual && p.minimum !== p.maximum ? (
            <input
              className="w-32 rounded-lg border p-2 text-right"
              aria-label={"Pay for " + p.name}
              type="number"
              inputMode="decimal"
              min={decimal(p.minimum)}
              max={decimal(p.maximum)}
              step="0.01"
              required
              value={choice.manual[p.key] ?? ""}
              onChange={(e) => change({ manual: { ...choice.manual, [p.key]: e.target.value } })}
            />
          ) : (
            <strong>{valid ? <MoneyText value={shares[p.key]} /> : "—"}</strong>
          )}
        </div>
      ))}
      {valid ? (
        <div aria-live="polite" className="rounded-lg bg-[var(--mint)] p-3 tabular-nums">
          <div className="flex justify-between font-bold">
            Pay now{" "}
            <span>
              <MoneyText value={decimal(total)} />
            </span>
          </div>
          <div className="flex justify-between">
            Due later{" "}
            <span>
              <MoneyText value={decimal(max - total)} />
            </span>
          </div>
        </div>
      ) : (
        <p role="alert" className="text-red-800">
          Enter an amount within the limits shown, or deselect an order.
        </p>
      )}
    </fieldset>
  );
}
