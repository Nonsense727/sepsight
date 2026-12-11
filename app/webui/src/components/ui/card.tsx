import * as React from "react";
import { cn } from "@/lib/utils";

// shadcn/ui Card, used as the dashboard "panel".
function Card({ className, ...props }: React.ComponentProps<"section">) {
  return <section data-slot="card" className={cn("rounded-xl border border-line bg-sf text-ink", className)} {...props} />;
}

function CardHeader({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="card-header" className={cn("flex items-center gap-2 border-b border-line px-3.5 py-3", className)} {...props} />;
}

function CardTitle({ className, ...props }: React.ComponentProps<"h2">) {
  return <h2 data-slot="card-title" className={cn("m-0 text-sm font-semibold", className)} {...props} />;
}

export { Card, CardHeader, CardTitle };
