import * as React from "react";
import { cn } from "@/lib/utils";

export function Input({ className, ...props }: React.ComponentProps<"input">) {
  return <input className={cn("w-full rounded-lg border border-line bg-surface px-3 py-2.5 text-ink outline-none placeholder:text-muted focus:border-brand focus:ring-2 focus:ring-brand/15", className)} {...props} />;
}
