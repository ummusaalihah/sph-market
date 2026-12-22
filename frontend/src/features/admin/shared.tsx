"use client";
import { confirmAction } from "@/components/confirmation";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { flexRender, getCoreRowModel, useReactTable, type ColumnDef } from "@tanstack/react-table";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api, ApiError, fieldErrors } from "@/lib/api/client";
import { useAuth } from "@/features/auth/auth-context";

export interface Page<T> { items: T[]; total: number; limit: number; offset: number }
export type Entity = { id: string };
export type MutationRequest = { path: string; method: "POST" | "PATCH" | "DELETE"; body?: unknown; headers?: HeadersInit; confirm?: string; batch?: "more" | "last" };

export function useAllowed(...codes: string[]) {
  const { user } = useAuth();
  return codes.some(code => user?.permissions.includes(code));
}

export function useResource<T>(key: readonly unknown[], path: string | null) {
  return useQuery({ queryKey: ["admin", ...key], queryFn: () => api.request<T>(path!), enabled: path !== null });
}

export function useAdminMutation() {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const busy = useRef(false);
  const [fields,setFields] = useState<Record<string,string>>({});
  const mutation = useMutation({
    mutationFn: ({ path, method, body, headers }: MutationRequest) => api.request<unknown>(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) }, {recoverMutation:true}),
    onSettled: (_, error, request) => {
      // Refresh once after the last write, or after a partial batch failure.
      if (request.path.endsWith("/price-preview")) return;
      if (error && !request.batch) return;
      if (!error && request.batch === "more") return;
      const deletedOffer = request.method === "DELETE" && request.path.startsWith("/admin/offers/")
        ? request.path.split("/").pop() : undefined;
      return queryClient.invalidateQueries({
        queryKey: ["admin"],
        predicate: (query) => !deletedOffer || query.queryKey[1] !== "offer" || query.queryKey[2] !== deletedOffer,
      });
    },
  });
  async function execute<T = unknown>(request: MutationRequest): Promise<T | undefined> {
    if (busy.current) return undefined;
    if (request.confirm && !(await confirmAction(request.confirm))) return undefined;
    busy.current = true;
    setFields({});
    setError(null);
    try { return await mutation.mutateAsync(request) as T; }
    catch (failure) {
      const errors = fieldErrors(failure instanceof ApiError ? failure.details : null);
      setFields(errors);
      const explanations = Object.entries(errors).filter(([,message])=>!(failure instanceof ApiError)||failure.message!==message).map(([name,message])=> " "+name.replaceAll("_"," ")+": "+message).join("");
      setError(failure instanceof ApiError ? `${failure.message}${explanations}${failure.requestId ? ` (request ${failure.requestId})` : ""}` : "The operation could not be completed.");
      return undefined;
    } finally { busy.current = false; }
  }
  return { execute, fields, pending: mutation.isPending, error, clearError: () => {setError(null);setFields({})} };
}

export function ErrorNotice({ error }: { error: string | null }) {
  const request = error?.match(/ \(request ([\w-]+)\)$/);
  return error ? <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">{request ? <>{error.slice(0,request.index)}<button type="button" title="Copy request ID" className="mt-2 block text-xs underline" onClick={()=>void navigator.clipboard?.writeText(request[1]).catch(()=>undefined)}>Copy request ID · {request[1]}</button></> : error}</p> : null;
}

export function QueryPanel<T>({ query, children, empty = "No records found." }: { query: ReturnType<typeof useResource<T>>; children: (data: T) => React.ReactNode; empty?: string }) {
  if (query.isPending) return <Card role="status">Loading…</Card>;
  if (query.isError && (query.data === undefined || (Array.isArray(query.data)&&!query.data.length) || (isPage(query.data)&&!query.data.items.length))) return <Card role="alert"><p className="font-semibold">{query.error instanceof ApiError?({401:"Session expired",403:"Access denied",404:"Record unavailable",429:"Please wait before retrying"} as Record<number,string>)[query.error.status]??"Could not load this area.":"Could not load this area."}</p><ErrorNotice error={query.error instanceof ApiError ? query.error.message + (query.error.requestId ? " (request "+query.error.requestId+")" : "") : "Check your connection and try again."}/><Button variant="outline" className="mt-4" onClick={() => void query.refetch()}>Try again</Button></Card>;
  const data = query.data;
  if (data === undefined) return <Card role="status">{empty}</Card>;
  if ((Array.isArray(data) && data.length === 0) || (isPage(data) && data.items.length === 0)) return <Card><p className="text-sm text-muted">{empty}</p></Card>;
  return <>{query.isError&&<Button variant="outline" onClick={()=>void query.refetch()}>Could not refresh. Try again</Button>}{children(data)}</>;
}

function isPage(value: unknown): value is Page<unknown> { return typeof value === "object" && value !== null && "items" in value && Array.isArray(value.items); }

export function DataTable<T>({ rows, columns, onSelect }: { rows: T[]; columns: ColumnDef<T>[]; onSelect?: (row: T) => void }) {
  const table = useReactTable({ data: rows, columns, getCoreRowModel: getCoreRowModel() });
  return <div className="overflow-x-auto rounded-xl border border-line bg-surface"><table className="w-full min-w-[560px] text-left text-sm"><thead className="bg-canvas text-xs uppercase tracking-wide text-muted">{table.getHeaderGroups().map(group => <tr key={group.id}>{group.headers.map(header => <th key={header.id} className="px-4 py-3 font-semibold">{header.isPlaceholder ? null : flexRender(header.column.columnDef.header, header.getContext())}</th>)}</tr>)}</thead><tbody>{table.getRowModel().rows.map(row => <tr key={row.id} onClick={onSelect ? () => onSelect(row.original) : undefined} tabIndex={onSelect?0:undefined} onKeyDown={onSelect?event=>{if(event.target===event.currentTarget&&(event.key==="Enter"||event.key===" ")){event.preventDefault();onSelect(row.original)}}:undefined} className={onSelect ? "cursor-pointer border-t border-line hover:bg-blue-50 focus-visible:bg-blue-50" : "border-t border-line"}>{row.getVisibleCells().map(cell => <td key={cell.id} className="px-4 py-3 align-top">{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>)}</tr>)}</tbody></table></div>;
}

export function Pager({ page, onChange }: { page: Page<unknown>; onChange: (offset: number) => void }) {
  return <div className="flex items-center justify-between gap-3 text-sm text-muted"><span>{page.total === 0 ? "0" : `${page.offset + 1}–${Math.min(page.offset + page.items.length, page.total)}`} of {page.total}</span><div className="flex gap-2"><Button variant="outline" disabled={page.offset === 0} onClick={() => onChange(Math.max(0, page.offset - page.limit))}>Previous</Button><Button variant="outline" disabled={page.offset + page.limit >= page.total} onClick={() => onChange(page.offset + page.limit)}>Next</Button></div></div>;
}

export function SearchBox({ value, onChange, placeholder = "Search" }: { value: string; onChange: (value: string) => void; placeholder?: string }) {
  return <Input type="search" value={value} onChange={event => onChange(event.target.value)} placeholder={placeholder} aria-label={placeholder} className="max-w-sm" />;
}

export function Status({ value }: { value: string | boolean | null | undefined }) {
  const label = typeof value === "boolean" ? (value ? "Active" : "Inactive") : value ?? "—";
  const status = typeof value === "boolean" ? (value ? "active" : "inactive") : (value ?? "").toLowerCase();
  const tone = statusTone(status);
  return <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-semibold capitalize ${tone}`}>{String(label).replaceAll("_", " ")}</span>;
}

export function statusTone(status: string): string {
  if (["paid","active", "published", "approved", "successful", "verified", "delivered", "ready", "completed", "qualified", "clear"].includes(status)) return "bg-green-100 text-green-800";
  if (["review required","received · review required","needs review","part paid","verifying","pending", "processing", "partially_processed", "needs_review", "requires_review", "awaiting_moq_resolution", "low_stock", "incomplete"].includes(status)) return "bg-amber-100 text-amber-800";
  if (["failed", "rejected", "out_of_stock", "unavailable", "unsuccessful"].includes(status)) return "bg-red-100 text-red-800";
  if (["open", "in_transit", "sent", "information"].includes(status)) return "bg-sky-100 text-sky-800";
  return "bg-slate-100 text-slate-700";
}

export function DateText({ value }: { value: string | null | undefined }) {
  return <>{value ? new Intl.DateTimeFormat("en-NG", { dateStyle: "medium", timeStyle: "short", timeZone: "Africa/Lagos" }).format(new Date(value)) : "—"}</>;
}

export function Money({ value, currency = "NGN" }: { value: string | number | null | undefined; currency?: string }) {
  if (value === null || value === undefined) return <>—</>;
  return <>{new Intl.NumberFormat("en-NG", { style: "currency", currency }).format(Number(value))}</>;
}

export function SectionHeading({ title, description, action }: { title: string; description?: string; action?: React.ReactNode }) {
  return <div className="flex flex-wrap items-start justify-between gap-4"><div><h2 className="text-2xl font-bold">{title}</h2>{description && <p className="mt-1 text-sm text-muted">{description}</p>}</div>{action}</div>;
}

export function FormField({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return <label className="block space-y-1.5 text-sm font-medium"><span>{label}</span>{children}{hint && <span className="block text-xs font-normal text-muted">{hint}</span>}</label>;
}

export function FormActions({ pending, cancel }: { pending: boolean; cancel: () => void }) {
  return <div className="flex gap-2"><Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button><Button type="button" variant="outline" onClick={cancel}>Cancel</Button></div>;
}

export function PermissionAction({ permission, children }: { permission: string; children: React.ReactNode }) {
  return useAllowed(permission) ? <>{children}</> : null;
}

export function Tabs({ items, current, onChange }: { items: string[]; current: string; onChange: (value: string) => void }) {
  return <div role="tablist" className="flex flex-wrap gap-2 border-b border-line pb-3">{items.map(item => <Button key={item} role="tab" aria-selected={item === current} variant={item === current ? "default" : "ghost"} onClick={() => onChange(item)}>{item}</Button>)}</div>;
}
