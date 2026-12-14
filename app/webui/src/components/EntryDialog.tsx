// "Хэмжилт оруулах": the nurse enters a set of vitals for one patient (POST /api/observations).
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { fmt, pct, sortBeds } from "@/lib/format";
import { t } from "@/lib/i18n";
import type { PatientRow, PatientsResp } from "@/lib/types";
import { useDash } from "@/state";

type Field = [key: string, label: string, min: number, max: number, step?: number];
// grouped like the paper ICU flowsheet (ЭМС А/611, СТ-1 хавсралт 4)
const VITALS: Field[] = [
  ["HR", "Пульс /мин", 20, 250],
  ["Resp", "Амьсгал /мин", 3, 70],
  ["O2Sat", "SpO2 %", 50, 100],
  ["SBP", "АД систол", 40, 260],
  ["DBP", "АД диастол", 10, 180],
  ["MAP", "АД дундаж", 20, 200],
  ["Temp", "Хэм °C", 30, 43, 0.1],
];
const NEURO: Field[] = [
  ["GCS", "Глазго 3–15", 3, 15],
  ["Pain", "Өвдөлт 0–10", 0, 10],
];
const RESP: Field[] = [
  ["FiO2", "FiO2 %", 21, 100],
  ["PEEP", "PEEP см H₂O", 0, 30],
];
const FLUID: Field[] = [
  ["Urine", "Шээс мл", 0, 5000],
  ["Intake", "Амаар орсон мл", 0, 5000],
];
const ALL = [...VITALS, ...NEURO, ...RESP, ...FLUID];
const EMPTY: Record<string, string> = Object.fromEntries(ALL.map(([k]) => [k, ""]));
const DEVICES: [string, string][] = [
  ["none", "Агаар (дэмжлэггүй)"],
  ["nasal", "Хамрын гуурс"],
  ["mask", "Маск"],
  ["niv", "Инвазив бус (NIV)"],
  ["vent", "Зохиомол амьсгал"],
];

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <fieldset className="col-span-full m-0 grid grid-cols-[repeat(auto-fill,minmax(130px,1fr))] gap-x-3 gap-y-2.5 border-0 border-t border-line p-0 pt-3">
      <legend className="cap float-left col-span-full mb-0.5 w-full">{t(title)}</legend>
      {children}
    </fieldset>
  );
}

export function EntryDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const { api, S, sel, select, refresh } = useDash();
  const qc = useQueryClient();
  // the patient list is taken when the dialog opens (live updates must not reset the picker)
  const [opts, setOpts] = useState<PatientRow[]>([]);
  const [pid, setPid] = useState("");
  const [vals, setVals] = useState(EMPTY);
  const [avpu, setAvpu] = useState("");
  const [dev, setDev] = useState("");
  const [note, setNote] = useState("");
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
    setDev("");
    setNote("");
  }
  function change(o: boolean) {
    if (!o) setOpts([]);
    onOpenChange(o);
  }

  const autoMap = vals.SBP !== "" && vals.DBP !== "" ? Math.round((+vals.SBP + 2 * +vals.DBP) / 3) : null;
  const num = ([k, l, min, max, step]: Field) => (
    <Label key={k}>
      {t(l)}
      <Input
        type="number" inputMode="decimal" min={min} max={max} step={step ?? "any"} value={vals[k]}
        placeholder={k === "MAP" && autoMap != null ? String(autoMap) : undefined}
        disabled={k === "PEEP" && dev !== "niv" && dev !== "vent"}
        onChange={(e) => setVals((v) => ({ ...v, [k]: e.target.value }))}
      />
    </Label>
  );

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const values: Record<string, number> = {};
    for (const [k] of ALL) if (vals[k] !== "") values[k] = +vals[k];
    if (values.MAP == null && autoMap != null) values.MAP = autoMap;
    if (values.FiO2 != null) values.FiO2 = values.FiO2 / 100; // stored as a fraction, like PhysioNet
    const txt = note.trim();
    if (!Object.keys(values).length && !txt && !avpu && !dev) return void toast(t("Утга эсвэл тэмдэглэл оруулна уу"));
    setBusy(true);
    const body = { pid, values, supp_o2: null, avpu: avpu || null, o2_device: dev || null, note: txt || null, source: "nurse" as const };
    const ok = await api.observe(body).catch(() => false);
    setBusy(false);
    if (!ok) return void toast(t("Хадгалж чадсангүй"));
    change(false);
    reset();
    select(body.pid);
    await refresh();
    const p = qc.getQueryData<PatientsResp>(["patients"])?.patients.find((x) => x.pid === body.pid);
    if (!Object.keys(values).length && !avpu && !dev) return void toast(t("Тэмдэглэл хадгаллаа"));
    toast(t("Хадгаллаа. NEWS2 = {a}, эрсдэл {b}", { a: p?.score?.news2 ?? "-", b: pct(p?.score?.risk) }));
  }

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogContent className="w-[min(720px,96vw)]">
        <form onSubmit={submit}>
          <DialogTitle>{t("Амин үзүүлэлт оруулах")}</DialogTitle>
          <DialogDescription>{fmt(clock)}</DialogDescription>
          <div className="mt-3 grid gap-y-3">
            <Label>
              {t("Өвчтөн")}
              <NativeSelect required value={pid} onChange={(e) => setPid(e.target.value)}>
                {opts.map((p) => <option key={p.pid} value={p.pid}>{p.bed} · {p.pid} ({p.mode === "ward" ? t("тасаг") : t("ЭМТ")})</option>)}
              </NativeSelect>
            </Label>
            <Group title="Амин үзүүлэлт">{VITALS.map(num)}</Group>
            <Group title="Ухаан, өвдөлт">
              {NEURO.map(num)}
              <Label className="col-span-2 max-[420px]:col-span-1">
                AVPU
                <NativeSelect value={avpu} onChange={(e) => setAvpu(e.target.value)}>
                  <option value="">—</option>
                  <option value="A">{t("Ухаантай (A)")}</option>
                  <option value="C">{t("Шинээр төөрөгдсөн (C)")}</option>
                  <option value="V">{t("Дуудлагад хариулна (V)")}</option>
                  <option value="P">{t("Өвдөлтөд хариулна (P)")}</option>
                  <option value="U">{t("Хариу урвалгүй (U)")}</option>
                </NativeSelect>
              </Label>
            </Group>
            <Group title="Амьсгалын дэмжлэг">
              <Label className="col-span-2 max-[420px]:col-span-1">
                {t("Төрөл")}
                <NativeSelect value={dev} onChange={(e) => setDev(e.target.value)}>
                  <option value="">—</option>
                  {DEVICES.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
                </NativeSelect>
              </Label>
              {RESP.map(num)}
            </Group>
            <Group title="Шингэн">{FLUID.map(num)}</Group>
            <Label className="border-t border-line pt-3">
              <span className="cap">{t("Тэмдэглэл")}</span>
              <textarea
                rows={4} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)}
                placeholder={t("Эмчилгээ, сувилгаанд гарсан онцлог байдал")}
                className="w-full resize-y rounded-lg border border-line bg-bg px-2.5 py-2 text-base text-ink placeholder:text-mut focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-acc"
              />
            </Label>
          </div>
          <p className="m-0 mt-4 flex justify-end gap-2.5">
            <DialogClose asChild><Button type="button">{t("Болих")}</Button></DialogClose>
            <Button type="submit" variant="default" disabled={busy}><Save />{t("Хадгалах")}</Button>
          </p>
        </form>
      </DialogContent>
    </Dialog>
  );
}
