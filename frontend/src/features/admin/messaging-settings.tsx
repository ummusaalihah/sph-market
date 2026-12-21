"use client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ErrorNotice, useAdminMutation, useResource } from "./shared";

const fields = {
  name: ["Business display name", 80],
  welcome: ["Welcome message", 400],
  handover: ["Handover confirmation", 400],
  hours: ["Support hours", 120],
  faq: ["Extra FAQ information", 300],
} as const;

const events = [
  "batch_schedule_changed",
  "order_received",
  "payment_confirmed",
  "balance_payment_confirmed",
  "order_ready",
  "order_cancelled",
  "refund_confirmed",
  "moq_unsuccessful",
  "moq_rollover_confirmed",
];
type Preferences = Partial<Record<keyof typeof fields, string>> & {
  enabled?: boolean;
  paused_events?: string[];
};

export function MessagingSettings() {
  const query = useResource<{ messaging?: Preferences; updated_at: string }>(
    ["business-settings"],
    "/admin/settings",
  );
  const status = useResource<{ provider: string }>(["messaging-status"], "/admin/conversations/diagnostics");
  const action = useAdminMutation();
  const prefs = query.data?.messaging ?? {};
  return (
    <details className="rounded-xl border border-line bg-white p-4">
      <summary className="cursor-pointer font-semibold">WhatsApp automation</summary>
      <form
        key={query.data?.updated_at}
        className="mt-3 space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          const messaging = Object.fromEntries(
            Array.from(data).filter(([key, value]) => key in fields && String(value).trim()),
          );
          void action.execute({
            method: "PATCH",
            path: "/admin/settings",
            body: {
              messaging: {
                ...messaging,
                enabled: data.has("enabled"),
                paused_events: events.filter((event) => !data.has(event)),
              },
            },
            confirm: "Apply these WhatsApp replies to future conversations?",
          });
        }}
      >
        <label>
          <input type="checkbox" name="enabled" defaultChecked={prefs.enabled ?? true} /> Automated replies
        </label>
        <p className="text-sm">
          Leave fields empty for defaults. Live provider activation is managed separately.
        </p>
        {(Object.keys(fields) as (keyof typeof fields)[]).map((key) => (
          <label key={key} className="block text-sm">
            {fields[key][0]}
            <Input maxLength={fields[key][1]} name={key} defaultValue={prefs[key] ?? ""} />
          </label>
        ))}
        <fieldset className="space-y-2">
          <legend>Transactional notifications</legend>
          <p className="text-sm">
            Chat provider · {status.data?.provider ?? "Unavailable"}. Delivery still requires consent and a
            configured template. Paused events are held for review.
          </p>
          {events.map((event) => (
            <label className="block capitalize" key={event}>
              <input type="checkbox" name={event} defaultChecked={!prefs.paused_events?.includes(event)} />{" "}
              {event.replaceAll("_", " ")}
            </label>
          ))}
        </fieldset>
        <ErrorNotice error={action.error} />
        <Button disabled={!query.data || action.pending}>Save messaging settings</Button>
      </form>
    </details>
  );
}
