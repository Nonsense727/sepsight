import * as React from "react";
import { cn } from "@/lib/utils";

// shadcn/ui Card, used as the dashboard "panel": hairline border, no decoration.
function Card({ className, ...props }: React.ComponentProps<"section">) {
  return (
    <section
      data-slot="card"
      className={cn("rounded-xl border border-line bg-sf text-ink shadow-[0_1px_2px_rgb(16_24_40/0.04)]", className)}
      {...props}
    />
  );
}

function CardHeader({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="card-header" className={cn("flex min-h-12 items-center gap-2 border-b border-line px-4 py-2.5", className)} {...props} />;
}

function CardTitle({ className, ...props }: React.ComponentProps<"h2">) {
  return <h2 data-slot="card-title" className={cn("m-0 font-display text-[15px] font-semibold tracking-[-.005em]", className)} {...props} />;
}

/** Section heading inside a card: icon + title, muted meta, actions on the right. */
function SectionHead({ icon, title, meta, children, className }: { icon?: React.ReactNode; title: React.ReactNode; meta?: React.ReactNode; children?: React.ReactNode; className?: string }) {
  return (
    <div className={cn("mb-3 flex flex-wrap items-center gap-x-2.5 gap-y-1.5", className)}>
      <h3 className="m-0 flex items-center gap-2 font-display text-[15px] font-semibold tracking-[-.005em] [&>svg.lucide]:text-mut">{icon}{title}</h3>
      {meta && <span className="text-xs text-mut">{meta}</span>}
      {children && <div className="ml-auto flex flex-wrap items-center gap-x-3 gap-y-1.5">{children}</div>}
    </div>
  );
}

export { Card, CardHeader, CardTitle, SectionHead };
