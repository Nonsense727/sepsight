import * as React from "react";
import { cn } from "@/lib/utils";

// shadcn/ui NativeSelect: a styled <select>, kept native so phones show their own picker.
function NativeSelect({ className, ...props }: React.ComponentProps<"select">) {
  return (
    <select
      data-slot="native-select"
      className={cn(
        "w-full min-h-11 rounded-lg border border-line bg-bg px-2.5 py-2 text-base text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acc",
        className,
      )}
      {...props}
    />
  );
}

export { NativeSelect };
