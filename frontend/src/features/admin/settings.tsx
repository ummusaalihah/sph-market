"use client";

import { useEffect, useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { DateText, ErrorNotice, FormField, QueryPanel, SectionHeading, useAdminMutation, useAllowed, useResource } from "./shared";

interface BusinessSettings { price_update_mode: string; default_markup_percentage: string; exchange_rate_buffer_percentage: string; rate_refresh_interval_minutes: number; rate_max_age_minutes: number; standard_refund_percentage: string; preorder_deposit_percentage: string; quote_validity_minutes: number; updated_at: string }
type Editable = Omit<BusinessSettings, "updated_at">;
const schema = z.object({ price_update_mode: z.enum(["automatic", "approval"]), default_markup_percentage: z.coerce.number().min(0), exchange_rate_buffer_percentage: z.coerce.number().min(0), rate_refresh_interval_minutes: z.coerce.number().int().positive(), rate_max_age_minutes: z.coerce.number().int().positive(), standard_refund_percentage: z.coerce.number().min(0).max(100), preorder_deposit_percentage: z.coerce.number().min(50).max(100), quote_validity_minutes: z.coerce.number().int().positive() });
const decimals: (keyof Editable)[] = ["default_markup_percentage", "exchange_rate_buffer_percentage", "standard_refund_percentage", "preorder_deposit_percentage"];
const labels: Record<keyof Editable, string> = { price_update_mode: "Price update mode", default_markup_percentage: "Default markup %", exchange_rate_buffer_percentage: "FX buffer %", rate_refresh_interval_minutes: "FX refresh interval (minutes)", rate_max_age_minutes: "Maximum FX rate age (minutes)", standard_refund_percentage: "Standard cancellation refund %", preorder_deposit_percentage: "Preorder deposit %", quote_validity_minutes: "Quote validity (minutes)" };
const groups: { title: string; description: string; fields: (keyof Editable)[] }[] = [
  { title: "Pricing", description: "Applies to future calculations and price changes.", fields: ["default_markup_percentage", "exchange_rate_buffer_percentage"] },
  { title: "Exchange rates", description: "Controls automatic rate refresh and freshness checks.", fields: ["rate_refresh_interval_minutes", "rate_max_age_minutes"] },
  { title: "Purchasing and payment", description: "Applies to new quotes and preorder qualification.", fields: ["preorder_deposit_percentage", "quote_validity_minutes"] },
  { title: "Cancellation and refunds", description: "Applies to the standard policy for new orders.", fields: ["standard_refund_percentage"] },
];

export function SettingsPage() {
  const allowed = useAllowed("settings.read"); const canUpdate = useAllowed("settings.update"); const query = useResource<BusinessSettings>(["business-settings"], allowed ? "/admin/settings" : null);
  if (!allowed) return <Card role="alert">Business settings are owner-only.</Card>;
  return <div className="space-y-5"><SectionHeading title="Business settings" description="Backend-enforced pricing, qualification, quote and refund defaults." /><QueryPanel query={query}>{settings => <SettingsEditor key={settings.updated_at} settings={settings} canUpdate={canUpdate} />}</QueryPanel></div>;
}

function SettingsEditor({ settings, canUpdate }: { settings: BusinessSettings; canUpdate: boolean }) {
  const [values, setValues] = useState<Record<keyof Editable, string>>({ price_update_mode: settings.price_update_mode, default_markup_percentage: settings.default_markup_percentage, exchange_rate_buffer_percentage: settings.exchange_rate_buffer_percentage, rate_refresh_interval_minutes: String(settings.rate_refresh_interval_minutes), rate_max_age_minutes: String(settings.rate_max_age_minutes), standard_refund_percentage: settings.standard_refund_percentage, preorder_deposit_percentage: settings.preorder_deposit_percentage, quote_validity_minutes: String(settings.quote_validity_minutes) });
  const [validation, setValidation] = useState<string | null>(null); const action = useAdminMutation();
  const dirty = (Object.keys(values) as (keyof Editable)[]).some(field => values[field] !== String(settings[field]));
  useEffect(() => { setValues({ price_update_mode: settings.price_update_mode, default_markup_percentage: settings.default_markup_percentage, exchange_rate_buffer_percentage: settings.exchange_rate_buffer_percentage, rate_refresh_interval_minutes: String(settings.rate_refresh_interval_minutes), rate_max_age_minutes: String(settings.rate_max_age_minutes), standard_refund_percentage: settings.standard_refund_percentage, preorder_deposit_percentage: settings.preorder_deposit_percentage, quote_validity_minutes: String(settings.quote_validity_minutes) }); }, [settings]);
  async function save(event: React.FormEvent) { event.preventDefault(); const parsed = schema.safeParse(values); if (!parsed.success) { setValidation("Check percentages and positive minute values."); return; } setValidation(null); const body = { ...values, rate_refresh_interval_minutes: parsed.data.rate_refresh_interval_minutes, rate_max_age_minutes: parsed.data.rate_max_age_minutes, quote_validity_minutes: parsed.data.quote_validity_minutes }; await action.execute({ path: "/admin/settings", method: "PATCH", body, confirm: "Update business settings? New quotes and prices may be affected." }); }
  return <Card className="space-y-4"><p className="text-xs text-muted">Last updated <DateText value={settings.updated_at} /></p><form onSubmit={save} className="space-y-6"><section className="space-y-3"><h3 className="font-semibold">Pricing</h3><FormField label={labels.price_update_mode}><select disabled={!canUpdate} className="w-full max-w-xs rounded-lg border border-line p-2.5" value={values.price_update_mode} onChange={e => setValues(current => ({ ...current, price_update_mode: e.target.value }))}><option value="automatic">Automatic</option><option value="approval">Owner approval</option></select></FormField></section>{groups.map(group => <section key={group.title} className="space-y-3 border-t border-line pt-4"><h3 className="font-semibold">{group.title}</h3><p className="text-xs text-muted">{group.description}</p><div className="grid gap-3 sm:grid-cols-2">{group.fields.map(field => <FormField key={field} label={labels[field]}><Input disabled={!canUpdate} required type="text" inputMode={decimals.includes(field) ? "decimal" : "numeric"} value={values[field]} onChange={e => setValues(current => ({ ...current, [field]: e.target.value }))} /></FormField>)}</div></section>)}<div className="space-y-3"><ErrorNotice error={validation ?? action.error} />{canUpdate && <Button type="submit" disabled={action.pending || !dirty}>{action.pending ? "Saving…" : "Save settings"}</Button>}{dirty && <p className="text-xs text-muted">Changes are unsaved. Existing order agreements remain based on their recorded snapshots.</p>}</div></form></Card>;
}
