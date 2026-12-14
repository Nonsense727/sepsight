// Bed status shown the same way everywhere: colour + icon + word (never colour alone).
import { CircleCheck, Eye, TriangleAlert } from "lucide-react";
import { t } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export type St = "bad" | "warn" | "ok";

export const STATUS: Record<St, { text: string; Icon: typeof Eye; tone: string; bar: string }> = {
  bad: { text: "Анхаарах", Icon: TriangleAlert, tone: "bg-badbg text-bad", bar: "bg-bad" },
  warn: { text: "Ажиглах", Icon: Eye, tone: "bg-warnbg text-warn", bar: "bg-warn" },
  ok: { text: "Тогтвортой", Icon: CircleCheck, tone: "bg-okbg text-ok", bar: "bg-ok" },
};

export function StatusPill({ st, n, className }: { st: St; n?: number; className?: string }) {
  const { text, Icon, tone } = STATUS[st];
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold [&_svg.lucide]:size-3.5", tone, className)}>
      <Icon />{t(text)}{n != null && <span className="num font-bold">{n}</span>}
    </span>
  );
}
