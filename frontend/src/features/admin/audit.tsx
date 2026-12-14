"use client";

import { useState } from "react";
import { Card } from "@/components/ui/card";
import { DataTable, DateText, Pager, QueryPanel, SectionHeading, useAllowed, useResource, type Page } from "./shared";

interface AuditEntry { id: string; action: string; entity_type: string; entity_id: string; actor_type: string; actor_id: string | null; request_id: string | null; created_at: string; old_values: Record<string, unknown> | null; new_values: Record<string, unknown> | null }

export function AuditPage() {
  const allowed = useAllowed("audit_logs.read"); const [offset, setOffset] = useState(0); const [selected, setSelected] = useState<string | null>(null);
  const list = useResource<Page<AuditEntry>>(["audit", offset], allowed ? `/admin/audit-logs?limit=20&offset=${offset}` : null); const detail = useResource<AuditEntry>(["audit-entry", selected], selected ? `/admin/audit-logs/${selected}` : null);
  if (!allowed) return <Card role="alert">Audit records are owner-only.</Card>;
  return <div className="space-y-5"><SectionHeading title="Audit logs" description="Recent administrative changes, including pricing and inventory history. The API does not offer server-side filters." /><QueryPanel query={list} empty="No audit records.">{page => <><DataTable rows={page.items} onSelect={row => setSelected(row.id)} columns={[{ accessorKey: "action", header: "Action" }, { accessorKey: "entity_type", header: "Entity" }, { accessorKey: "entity_id", header: "Entity ID" }, { accessorKey: "actor_type", header: "Actor" }, { accessorKey: "created_at", header: "When", cell: ({ row }) => <DateText value={row.original.created_at} /> }]} /><Pager page={page} onChange={setOffset} /></>}</QueryPanel>{selected && <QueryPanel query={detail}>{entry => <Card className="space-y-3"><h3 className="font-semibold">{entry.action}</h3><p className="text-sm">{entry.entity_type} {entry.entity_id} · actor {entry.actor_type} {entry.actor_id}</p><p className="text-xs text-muted">Request ID: {entry.request_id ?? "unavailable"}</p><div className="grid gap-3 text-xs sm:grid-cols-2"><div><h4 className="font-semibold">Before</h4><pre className="overflow-x-auto rounded-lg bg-canvas p-3">{JSON.stringify(entry.old_values, null, 2)}</pre></div><div><h4 className="font-semibold">After</h4><pre className="overflow-x-auto rounded-lg bg-canvas p-3">{JSON.stringify(entry.new_values, null, 2)}</pre></div></div></Card>}</QueryPanel>}</div>;
}
