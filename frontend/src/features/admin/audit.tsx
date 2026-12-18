"use client";

import { useState } from "react";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { DataTable, DateText, Pager, QueryPanel, SectionHeading, Tabs, useAllowed, useResource, type Page } from "./shared";

interface AuditEntry { id: string; action: string; entity_type: string; entity_id: string; actor_type: string; actor_id: string | null; actor_name: string | null; actor_role: string | null; request_id: string | null; created_at: string; old_values: Record<string, unknown> | null; new_values: Record<string, unknown> | null }
function label(value: string) { return value.replaceAll("_", " ").replaceAll(".", " · "); }

export function AuditPage() {
  const allowed = useAllowed("audit_logs.read");
  const [scope, setScope] = useState("business");
  const [actor, setActor] = useState("");
  const [action, setAction] = useState("");
  const [entity, setEntity] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [requestId, setRequestId] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const params = new URLSearchParams({ limit: "20", offset: String(offset), scope });
  if (actor) params.set("actor", actor);
  if (action) params.set("action", action);
  if (entity) params.set("entity_type", entity);
  if (start) params.set("start_date", start);
  if (end) params.set("end_date", end);
  if (requestId) params.set("request_id", requestId);
  const list = useResource<Page<AuditEntry>>(["audit", params.toString()], allowed && (!start || !end || start <= end) ? `/admin/audit-logs?${params}` : null);
  const detail = useResource<AuditEntry>(["audit-entry", selected], selected ? `/admin/audit-logs/${selected}` : null);
  if (!allowed) return <Card role="alert">Audit records are owner-only.</Card>;
  return <div className="space-y-5"><SectionHeading title="Audit logs" description="Review business changes and sign-in activity. Records are read only." /><Tabs items={["business", "security"]} current={scope} onChange={value => { setScope(value); setOffset(0); }} />
    <Card className="space-y-3"><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><label className="text-sm">Actor name or username<Input value={actor} onChange={event => { setActor(event.target.value); setOffset(0); }} /></label><label className="text-sm">Action<Input value={action} onChange={event => { setAction(event.target.value); setOffset(0); }} placeholder="e.g. inventory.adjust" /></label><label className="text-sm">Record type<Input value={entity} onChange={event => { setEntity(event.target.value); setOffset(0); }} placeholder="e.g. orders" /></label><label className="text-sm">Request ID<Input value={requestId} onChange={event => { setRequestId(event.target.value); setOffset(0); }} /></label><label className="text-sm">From (Lagos)<Input type="date" value={start} onChange={event => { setStart(event.target.value); setOffset(0); }} /></label><label className="text-sm">To (Lagos)<Input type="date" value={end} onChange={event => { setEnd(event.target.value); setOffset(0); }} /></label></div>{start && end && start > end && <p role="alert" className="text-sm text-red-700">Start date must be on or before end date.</p>}</Card>
    {(!start || !end || start <= end) && <QueryPanel query={list} empty="No audit records match these filters.">{page => <><DataTable rows={page.items} onSelect={row => setSelected(row.id)} columns={[{ accessorKey: "action", header: "Action", cell: ({ row }) => label(row.original.action) }, { accessorKey: "entity_type", header: "Record", cell: ({ row }) => label(row.original.entity_type) }, { accessorKey: "actor_name", header: "Actor", cell: ({ row }) => row.original.actor_name ?? row.original.actor_type }, { accessorKey: "created_at", header: "When", cell: ({ row }) => <DateText value={row.original.created_at} /> }]} /><Pager page={page} onChange={setOffset} /></>}</QueryPanel>}
    {selected && <QueryPanel query={detail}>{entry => <Card className="space-y-3"><h3 className="font-semibold">{label(entry.action)}</h3><p className="text-sm">{label(entry.entity_type)} · {entry.actor_name ?? entry.actor_type}{entry.actor_role ? ` (${entry.actor_role})` : ""} · <DateText value={entry.created_at} /></p><p className="text-xs text-muted">Request ID: {entry.request_id ?? "unavailable"}</p><div className="grid gap-3 text-xs sm:grid-cols-2"><div><h4 className="font-semibold">Before</h4><pre className="overflow-x-auto rounded-lg bg-canvas p-3">{JSON.stringify(entry.old_values, null, 2)}</pre></div><div><h4 className="font-semibold">After</h4><pre className="overflow-x-auto rounded-lg bg-canvas p-3">{JSON.stringify(entry.new_values, null, 2)}</pre></div></div><details className="text-xs text-muted"><summary className="cursor-pointer">Technical identifiers</summary><p>Entity: {entry.entity_id}</p><p>Actor: {entry.actor_id ?? "—"}</p></details></Card>}</QueryPanel>}
  </div>;
}
