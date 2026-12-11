// Admission (simulator): browse hospital-B records and admit one to a free ICU or ward bed.
import { useEffect, useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, ClipboardPen, Monitor, UserPlus, X } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { sim } from "@/lib/api";
import type { Unit } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useDash } from "@/state";

const UN: Record<Unit, string> = { icu: "ЭМТ", ward: "Тасаг" };
const ST: Record<string, string> = { icu: "ЭМТ-д хэвтэж буй", ward: "Тасагт хэвтэж буй", done: "гарсан" };
const FILTERS = { q: "", sex: "", age_min: "", age_max: "", h_min: "", h_max: "", septic: "" };
type Filters = typeof FILTERS;

const fl = "grid gap-[3px] text-xs text-mut";
const fi = "min-h-9 px-2 py-1.5 text-sm";

export function AdmitDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const { tab, setPending, soon } = useDash();
  const qc = useQueryClient();
  const [unit, setUnit] = useState<Unit>("icu");
  const [sort, setSort] = useState({ key: "pid", desc: false });
  const [page, setPage] = useState(0);
  const [f, setF] = useState<Filters>(FILTERS);
  const [fq, setFq] = useState<Filters>(FILTERS); // filters after the 300 ms debounce
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => { setFq(f); setPage(0); }, 300);
    return () => clearTimeout(t);
  }, [f]);
  // opening: admit to the tab in view, with fresh bed counts
  useEffect(() => {
    if (!open) return;
    setUnit(tab);
    qc.invalidateQueries({ queryKey: ["sim"] });
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const simQ = useQuery({ queryKey: ["sim"], queryFn: () => sim.status().catch(() => null) });
  const units = simQ.data?.units || {};
  const full = (units[unit]?.used || 0) >= (units[unit]?.beds || 0);

  const prm = new URLSearchParams({ sort: sort.key, desc: String(sort.desc), page: String(page), size: "50" });
  for (const [k, v] of Object.entries(fq)) if (v.trim() !== "") prm.set(k, v.trim());
  const cat = useQuery({
    queryKey: ["catalog", prm.toString()],
    queryFn: () => sim.catalog(prm),
    enabled: open,
    placeholderData: keepPreviousData,
  });
  const r = cat.data;
  const a = r?.total ? r.page * r.size + 1 : 0;
  const b = r ? Math.min(r.total, (r.page + 1) * r.size) : 0;

  async function admit(pid: string) {
    setBusy(pid);
    const out = await sim.admit(pid, unit).catch(() => ({ ok: false, bed: undefined, detail: undefined }));
    if (!out.ok) {
      toast(out.detail || "Хүлээн авч чадсангүй");
      setBusy(null);
      return;
    }
    toast(`${pid} → ${out.bed} (${UN[unit]})`);
    setPending(pid);
    await qc.invalidateQueries({ queryKey: ["sim"] });
    await qc.invalidateQueries({ queryKey: ["catalog"] });
    setBusy(null);
    soon(1200);
  }

  const th = (key: string, text: string, right = false) => (
    <TableHead className={cn(right && "text-right")}>
      <button
        type="button"
        className="inline-flex cursor-pointer items-center gap-[3px] border-0 bg-transparent p-0 font-semibold"
        onClick={() => { setSort((s) => ({ key, desc: s.key === key ? !s.desc : false })); setPage(0); }}
      >
        {text}{sort.key === key ? (sort.desc ? " ▼" : " ▲") : ""}
      </button>
    </TableHead>
  );
  const set = (k: keyof Filters) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF((x) => ({ ...x, [k]: e.target.value }));

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[min(1120px,96vw)]">
        <div className="flex items-start gap-2.5">
          <div className="flex-1">
            <DialogTitle>Өвчтөн хүлээн авах</DialogTitle>
            <DialogDescription>
              Симулятор: PhysioNet 2019, B эмнэлгийн нэргүй бичлэгүүд (сургалтад ороогүй). Бодит эмнэлэгт ЭМТ-ийн өвчтөн мониторын ADT мессежээр автоматаар орж ирнэ, тасагт сувилагч бүртгэнэ.
            </DialogDescription>
          </div>
          <DialogClose asChild><Button size="sm"><X />Хаах</Button></DialogClose>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[13px]">
          Хаана хүлээн авах:
          {(Object.keys(UN) as Unit[]).map((k) => {
            const free = (units[k]?.beds || 0) - (units[k]?.used || 0);
            return (
              <button
                key={k}
                type="button"
                aria-pressed={unit === k}
                onClick={() => setUnit(k)}
                className={cn(
                  "inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-line bg-sf2 px-2.5 py-2 text-[13px] font-semibold text-mut",
                  unit === k && "border-acc bg-accbg text-ink",
                )}
              >
                {k === "icu" ? <Monitor /> : <ClipboardPen />}{UN[k]} <span className="rounded-full bg-sf px-1.5 py-px text-[11px] text-mut">сул {free}/{units[k]?.beds || 0}</span>
              </button>
            );
          })}
        </div>
        <div className="my-3 grid grid-cols-[repeat(auto-fit,minmax(118px,1fr))] gap-2">
          <label className={fl}>ID<Input className={fi} placeholder="p1000…" autoComplete="off" value={f.q} onChange={set("q")} /></label>
          <label className={fl}>Хүйс
            <NativeSelect className={fi} value={f.sex} onChange={set("sex")}><option value="">бүгд</option><option value="эр">эр</option><option value="эм">эм</option></NativeSelect>
          </label>
          <label className={fl}>Нас (доод)<Input className={fi} type="number" min={0} max={120} value={f.age_min} onChange={set("age_min")} /></label>
          <label className={fl}>Нас (дээд)<Input className={fi} type="number" min={0} max={120} value={f.age_max} onChange={set("age_max")} /></label>
          <label className={fl}>Бичлэг ≥ цаг<Input className={fi} type="number" min={1} value={f.h_min} onChange={set("h_min")} /></label>
          <label className={fl}>Бичлэг ≤ цаг<Input className={fi} type="number" min={1} value={f.h_max} onChange={set("h_max")} /></label>
          <label className={fl}>Сепсис болсон (демо)
            <NativeSelect className={fi} value={f.septic} onChange={set("septic")}><option value="">бүгд</option><option value="1">тийм</option><option value="0">үгүй</option></NativeSelect>
          </label>
        </div>
        <div className="max-h-[52vh] overflow-auto rounded-[10px] border border-line">
          <Table>
            <TableHeader>
              <TableRow>
                {th("pid", "ID")}{th("age", "Нас", true)}{th("sex", "Хүйс")}{th("hours", "Бичлэгийн урт", true)}{th("septic", "Сепсис (демо)")}
                <TableHead>Төлөв</TableHead><TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {r?.rows.length ? r.rows.map((x) => (
                <TableRow key={x.pid}>
                  <TableCell className="num">{x.pid}</TableCell>
                  <TableCell className="num text-right">{x.age}</TableCell>
                  <TableCell>{x.sex}</TableCell>
                  <TableCell className="num text-right">{x.hours} ц</TableCell>
                  <TableCell>{x.septic ? <Badge variant="bad" className="font-medium">тийм</Badge> : <Badge className="font-medium">үгүй</Badge>}</TableCell>
                  <TableCell className="src">{ST[x.state || ""] || ""}</TableCell>
                  <TableCell className="text-right">
                    <Button size="sm" variant="default" disabled={!!x.state || full || busy === x.pid} onClick={() => admit(x.pid)}>
                      <UserPlus />{UN[unit]}-д авах
                    </Button>
                  </TableCell>
                </TableRow>
              )) : (
                <TableRow><TableCell colSpan={7} className="py-7 text-center text-mut">{r ? "Шүүлтүүрт тохирох өвчтөн алга" : ""}</TableCell></TableRow>
              )}
            </TableBody>
          </Table>
        </div>
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-[13px] text-mut">
          <span>{r ? `${a.toLocaleString()}–${b.toLocaleString()} / нийт ${r.total.toLocaleString()} өвчтөн${full ? ` · ${UN[unit]}-д сул ор алга` : ""}` : ""}</span>
          <span className="flex gap-1.5">
            <Button size="sm" disabled={!r || r.page <= 0} onClick={() => setPage((p) => p - 1)}><ChevronLeft />Өмнөх</Button>
            <Button size="sm" disabled={!r || b >= r.total} onClick={() => setPage((p) => p + 1)}>Дараах<ChevronRight /></Button>
          </span>
        </div>
        <div className="src mt-1.5">
          "Сепсис (демо)" багана зөвхөн демод зориулсан: бодит эмнэлэгт урьдчилан мэдэгдэхгүй. Нэг оронд нэг өвчтөн; бичлэг дуусахад өвчтөн гарч ор суллагдана.
        </div>
      </DialogContent>
    </Dialog>
  );
}
