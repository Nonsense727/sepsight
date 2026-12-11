import { Toaster as Sonner, type ToasterProps } from "sonner";

// Small inverted toast at the bottom centre, like the old dashboard.
function Toaster(props: ToasterProps) {
  return (
    <Sonner
      position="bottom-center"
      duration={2600}
      toastOptions={{
        unstyled: true,
        classNames: { toast: "rounded-lg bg-ink px-4 py-2.5 text-[14px] text-bg shadow-lg" },
      }}
      {...props}
    />
  );
}

export { Toaster };
