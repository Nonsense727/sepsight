import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

// Status tag (pill). Variants follow the dashboard's alarm colours.
const badgeVariants = cva(
  "inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold [&_svg.lucide]:size-3.5",
  {
    variants: {
      variant: {
        bad: "bg-badbg text-bad",
        warn: "bg-warnbg text-warn",
        ok: "bg-okbg text-ok",
        none: "bg-sf2 text-mut",
      },
    },
    defaultVariants: { variant: "none" },
  },
);

export type BadgeVariant = NonNullable<VariantProps<typeof badgeVariants>["variant"]>;

function Badge({ className, variant, ...props }: React.ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return <span data-slot="badge" className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export { Badge, badgeVariants };
