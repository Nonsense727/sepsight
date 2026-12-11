// "Хэмжилт оруулах": the nurse enters a set of vitals for one patient (POST /api/observations).
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { fmt, pct, sortBeds } from "@/lib/format";
import type { PatientRow, PatientsResp } from "@/lib/types";
import { useDash } from "@/state";

const FIELDS: [key: string, label: string, min: number, max: number, step?: number][] = [
  ["HR", "Зүрхний цохилт /мин", 20, 250],
  ["Resp", "Амьсгал /мин", 3, 70],
  ["SBP", "Систолын даралт", 40, 260],
  ["DBP", "Диастолын даралт", 10, 180],
  ["O2Sat", "SpO2 %", 50, 100],
  ["Temp", "Биеийн хэм °C", 30, 43, 0.1],
];
const EMPTY = { HR: "", Resp: "", SBP: "", DBP: "", O2Sat: "", Temp: "" } as Record<string, string>;

export function EntryDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const { api, S, sel, select, refresh } = useDash();
  const qc = useQueryClient();
  // the patient list is taken when the dialog opens (live updates must not reset the picker)
  const [opts, setOpts] = useState<PatientRow[]>([]);
  const [pid, setPid] = useState("");
  const [vals, setVals] = useState(EMPTY);
  const [avpu, setAvpu] = useState("");
  const [o2, setO2] = useState(false);
  const [busy, setBusy] = useState(false);
  const [clock, setClock] = useState<string | null>(null);

  if (open && !opts.length && S.patients.length) {
    const all = sortBeds(S.patients, S.threshold);
    setOpts(all);
    setPid(sel && all.some((p) => p.pid === sel) ? sel : all[0].pid);
    setClock(S.clock);
  }

  function reset() {
    setVals(EMPTY);
    setAvpu("");
    setO2(false);
  }
  function change(o: boolean) {
    if (!o) setOpts([]);
    onOpenChange(o);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const values: Record<string, number> = {};
    for (const [k] of FIELDS) if (vals[k] !== "") values[k] = +vals[k];
    if (!Object.keys(values).length) return void toast("Дор хаяж нэг утга оруулна уу");
    setBusy(true);
    const body = { pid, values, supp_o2: o2, avpu: avpu || null, source: "nurse" as const };
    const ok = await api.observe(body).catch(() => false);
    setBusy(false);
    if (!ok) return void toast("Хадгалж чадсангүй");
    change(false);
    reset();
    select(body.pid);
    await refresh();
    const p = qc.getQueryData<PatientsResp>(["patients"])?.patients.find((x) => x.pid === body.pid);
    toast(`Хадгаллаа. NEWS2 = ${p?.score?.news2 ?? "-"}, эрсдэл ${pct(p?.score?.risk)}`);
  }

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogContent>
        <form onSubmit={submit}>
          <DialogTitle>Амин үзүүлэлт оруулах</DialogTitle>
          <DialogDescription>Хэмжилтийн цаг: {fmt(clock)} (симуляцийн цаг)</DialogDescription>
          <div className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2.5">
            <Label className="col-span-2">
              Өвчтөн
              <NativeSelect required value={pid} onChange={(e) => setPid(e.target.value)}>
                {opts.map((p) => <option key={p.pid} value={p.pid}>{p.bed} · {p.pid} ({p.mode === "ward" ? "тасаг" : "ЭМТ"})</option>)}
              </NativeSelect>
            </Label>
            {FIELDS.map(([k, l, min, max, step]) => (
              <Label key={k}>
                {l}
                <Input type="number" inputMode="decimal" min={min} max={max} step={step} value={vals[k]} onChange={(e) => setVals((v) => ({ ...v, [k]: e.target.value }))} />
              </Label>
            ))}
            <Label>
              Ухаан санаа
              <NativeSelect value={avpu} onChange={(e) => setAvpu(e.target.value)}>
                <option value="">— оруулаагүй —</option>
                <option value="A">Ухаантай (A)</option>
                <option value="C">Шинээр төөрөгдсөн</option>
                <option value="V">Дуудлагад хариулна (V)</option>
                <option value="P">Өвдөлтөд хариулна (P)</option>
                <option value="U">Хариу урвалгүй (U)</option>
              </NativeSelect>
            </Label>
            <Label className="flex items-center gap-2">
              <Checkbox checked={o2} onCheckedChange={(c) => setO2(c === true)} />
              Нэмэлт хүчилтөрөгч авч байгаа
            </Label>
          </div>
          <p className="m-0 mt-4 flex justify-end gap-2.5">
            <DialogClose asChild><Button type="button">Болих</Button></DialogClose>
            <Button type="submit" variant="default" disabled={busy}><Save />Хадгалах</Button>
          </p>
        </form>
      </DialogContent>
    </Dialog>
  );
}
