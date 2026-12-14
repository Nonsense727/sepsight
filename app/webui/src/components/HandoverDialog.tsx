// "Ээлж хүлээлцэх": the latest ISBAR report of every admitted patient, refresh all, print.
import { useQuery } from "@tanstack/react-query";
import { Printer, RefreshCw, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { isbar } from "@/lib/api";
import { fmt } from "@/lib/format";
import { t } from "@/lib/i18n";
import type { HandoverRow } from "@/lib/types";
import { useDash } from "@/state";
import { Empty } from "./BedBoard";
import { ISBAR_ROWS, IsbarBody, isbarSource } from "./Isbar";

const esc = (s: unknown) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);

function printSheet(list: HandoverRow[], clock: string | null) {
  const w = window.open("", "_blank");
  if (!w) return;
  const body = list.map((x) => `<div class="hcard"><h4>${esc(x.bed)} <span class="src">${esc(x.pid)} · ${x.mode === "ward" ? t("тасаг") : t("ЭМТ")}</span></h4>
    ${x.report
      ? `<dl class="isb">${ISBAR_ROWS.map(([k, l, n]) => `<dt>${l}</dt><dd><small>${esc(t(n))}</small>${esc(x.report![k])}</dd>`).join("")}</dl><div class="src">${esc(isbarSource(x.report))}</div>`
      : `<div class="src">${t("Тайлан алга")}</div>`}</div>`).join("");
  w.document.write(`<!doctype html><meta charset="utf-8"><title>${t("Ээлж хүлээлцэх")}</title><style>body{font:13px/1.5 Inter,system-ui,sans-serif;margin:24px}.hcard{border:1px solid #ccc;border-radius:8px;padding:8px 12px;margin:10px 0;break-inside:avoid}.isb{display:grid;grid-template-columns:24px 1fr;gap:4px 8px;margin:6px 0}.isb dt{font-weight:700}.isb dd{margin:0}.isb small{display:block;color:#666;font-size:10px;text-transform:uppercase}.src{color:#666;font-size:11px}h4{margin:0}</style><h2>${t("Ээлж хүлээлцэх")} (ISBAR) · ${fmt(clock)}</h2>${body}`);
  w.document.close();
  w.focus();
  w.print();
}

export function HandoverDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const { S } = useDash();
  const q = useQuery({ queryKey: ["handover"], queryFn: isbar.handover, enabled: open, staleTime: 0, refetchOnMount: "always" });
  const list = q.data ?? [];
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[min(1120px,96vw)]">
        <div className="flex flex-wrap items-start gap-2">
          <div className="min-w-[220px] flex-1">
            <DialogTitle>{t("Ээлж хүлээлцэх")} (ISBAR)</DialogTitle>
            <DialogDescription>{t("Сүүлийн тайлан")}{S.isbar_auto === false ? "" : " · " + t("08:00, 20:00-д автоматаар")}</DialogDescription>
          </div>
          <Button size="sm" onClick={async () => {
            const r = await isbar.all().catch(() => null);
            toast(r ? t("{n} тайлан бэлдэж байна (4 сек зайтай)", { n: r.queued }) : t("Тайлан гаргаж чадсангүй"));
          }}><RefreshCw />{t("Бүгдийг шинэчлэх")}</Button>
          <Button size="sm" onClick={() => printSheet(list, S.clock)}><Printer />{t("Хэвлэх")}</Button>
          <DialogClose asChild><Button size="sm"><X />{t("Хаах")}</Button></DialogClose>
        </div>
        {q.data && !list.length ? <Empty>{t("Өвчтөн алга")}</Empty> : list.map((x) => (
          <div key={x.pid} className="mt-3 rounded-xl border border-line px-4 py-3">
            <h4 className="m-0 mb-1 flex items-center gap-2 font-display text-[15px] font-semibold">{x.bed} <span className="src font-normal">{x.pid} · {x.mode === "ward" ? t("тасаг") : t("ЭМТ")}</span></h4>
            {x.report ? <IsbarBody r={x.report} /> : <div className="src">{t("Тайлан алга")}</div>}
          </div>
        ))}
      </DialogContent>
    </Dialog>
  );
}
