import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const variants = cva("inline-flex items-center justify-center gap-2 rounded-lg text-sm font-semibold transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:pointer-events-none disabled:opacity-50", {
  variants: {
    variant: {
      default: "bg-brand px-4 py-2.5 text-white hover:opacity-90",
      outline: "border border-line bg-surface px-4 py-2.5 text-ink hover:bg-canvas",
      ghost: "px-3 py-2 text-ink hover:bg-canvas",
    },
  },
  defaultVariants: { variant: "default" },
});

export function Button({ className, variant, asChild = false, ...props }: React.ComponentProps<"button"> & VariantProps<typeof variants> & { asChild?: boolean }) {
  const Component = asChild ? Slot : "button";
  return <Component className={cn(variants({ variant }), className)} {...props} />;
}
