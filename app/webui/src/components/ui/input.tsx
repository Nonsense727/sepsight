import * as React from "react";
import { cn } from "@/lib/utils";

function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <input
      type={type}
      data-slot="input"
      className={cn(
        "w-full min-h-11 rounded-lg border border-line bg-bg px-2.5 py-2 text-base text-ink placeholder:text-mut focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acc",
        className,
      )}
      {...props}
    />
  );
}

export { Input };
