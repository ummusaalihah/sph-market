import { Card } from "@/components/ui/card";

export function SummaryCard({ title, value, note }: { title: string; value: string; note: string }) {
  return <Card><p className="text-sm font-medium text-muted">{title}</p><p className="mt-4 text-2xl font-bold">{value}</p><p className="mt-2 text-xs text-muted">{note}</p></Card>;
}
