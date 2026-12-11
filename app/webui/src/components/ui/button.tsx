import * as React from "react";
import { Slot } from "radix-ui";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

// shadcn/ui Button. "outline" is the dashboard's ordinary button, "default" the primary (blue) one,
// "top" / "topPrimary" the buttons on the dark top bar.
const buttonVariants = cva(
  "inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border font-[inherit] cursor-pointer transition-colors disabled:cursor-default disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acc",
  {
    variants: {
      variant: {
        default: "border-acc bg-acc text-white font-semibold hover:brightness-110",
        outline: "border-line bg-sf text-ink hover:border-mut disabled:hover:border-line",
        ghost: "border-transparent bg-transparent hover:bg-sf2",
        destructive: "border-bad bg-bad text-white font-semibold hover:brightness-110",
        top: "border-[#323b44] bg-[#1f262d] text-[#e8ebee] hover:border-[#5a6571]",
        topPrimary: "border-[#2f7be0] bg-[#2f7be0] text-white font-semibold hover:brightness-110",
      },
      size: {
        default: "min-h-10 px-3.5 py-2",
        sm: "min-h-[30px] px-2.5 py-1 text-xs",
        icon: "size-9 justify-center p-0",
      },
    },
    defaultVariants: { variant: "outline", size: "default" },
  },
);

function Button({
  className,
  variant,
  size,
  asChild = false,
  ...props
}: React.ComponentProps<"button"> & VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : "button";
  return <Comp data-slot="button" className={cn(buttonVariants({ variant, size, className }))} {...props} />;
}

export { Button, buttonVariants };
