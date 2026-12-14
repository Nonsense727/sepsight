// Labels, formats and status rules shared by the whole dashboard.
import type { Level, PatientRow, Unit } from "./types";
import { t } from "./i18n";

const NAMES: Record<string, string> = {
  HR: "Зүрхний цохилт", MAP: "Дундаж даралт", SBP: "Систолын даралт", DBP: "Диастолын даралт", Resp: "Амьсгал",
  Temp: "Биеийн хэм", O2Sat: "SpO2", ShockIndex: "Шокийн индекс", PulsePressure: "Импульсийн даралт",
  ICULOS: "Хэвтсэн хугацаа (≤48ц)", HospAdmTime: "Эмнэлэгт хэвтсэнээс хойш", Age: "Нас", Gender: "Хүйс",
  WBC: "Цагаан эс (WBC)", Lactate: "Лактат", Creatinine: "Креатинин", Platelets: "Тромбоцит", Bilirubin_total: "Билирубин",
};
// suffix → label template ({b} = feature name, {n} = window hours); read through t() in label()
const SUF: [string, string][] = [
  ["_hours_since", "{b} (хэмжснээс хойших цаг)"], ["_measured", "{b} (энэ цагт хэмжсэн эсэх)"],
  ["_dev_base", "{b} (өөрийн суурь түвшнээс зөрөх)"], ["_change", "{b} (өмнөхөөс өөрчлөлт)"], ["_mean", "{b} ({n}ц дундаж)"],
  ["_min", "{b} ({n}ц хамгийн бага)"], ["_max", "{b} ({n}ц хамгийн их)"], ["_std", "{b} ({n}ц хэлбэлзэл)"], ["_count", "{b} ({n}ц хэмжилтийн тоо)"], ["_delta", "{b} ({n}ц өөрчлөлт)"],
];

/** Human (Mongolian, t() for English) name of a model feature, e.g. "HR_6_mean" → "Зүрхний цохилт (6ц дундаж)". */
export function label(f: string): string {
  for (const [s, tpl] of SUF) {
    const i = f.indexOf(s);
    if (i > 0) {
      const b = t(NAMES[f.slice(0, i)] || f.slice(0, i));
      return t(tpl, { b, n: f.slice(i + s.length) });
    }
  }
  return t(NAMES[f] || f);
}

export type Tone = "bad" | "warn" | "ok" | "none";

export const LVL: Record<Level, [string, Tone]> = {
  none: ["Эрсдэлгүй", "ok"], low: ["Бага", "ok"], medium: ["Дунд", "warn"], high: ["Өндөр", "bad"],
};
export const PARTS: Record<string, string> = {
  Resp: "Амьсгал", O2Sat: "SpO2", SBP: "Систол", HR: "Пульс", Temp: "Хэм", O2: "Нэмэлт O2", AVPU: "Ухаан",
};

const pad = (n: number) => String(n).padStart(2, "0");
export const hm = (d: Date) => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
export const fmt = (iso: string | Date | null | undefined) => {
  if (!iso) return "--";
  const d = new Date(iso);
  return `${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${hm(d)}`;
};
export const pct = (r: number | null | undefined) => (r == null ? "--" : (r * 100).toFixed(r < 0.1 ? 1 : 0) + "%");

export const riskCls = (r: number | null | undefined, thr: number): Tone =>
  r == null ? "none" : r >= thr ? "bad" : r >= thr / 2 ? "warn" : "ok";

export function status(p: PatientRow, thr: number): "bad" | "warn" | "ok" {
  const r = riskCls(p.score?.risk, thr);
  const l = p.score ? LVL[p.score.level][1] : "none";
  return r === "bad" || l === "bad" ? "bad" : r === "warn" || l === "warn" ? "warn" : "ok";
}

export const unitOf = (p: { mode: string }): Unit => (p.mode === "ward" ? "ward" : "icu");

/** Beds sorted by status (bad first) then by risk, high first. */
export function sortBeds(ps: PatientRow[], thr: number): PatientRow[] {
  const rank = { bad: 0, warn: 1, ok: 2 };
  return [...ps].sort((a, b) => rank[status(a, thr)] - rank[status(b, thr)] || (b.score?.risk ?? 0) - (a.score?.risk ?? 0));
}

export const sexTxt = (g: number | null | undefined) => (g == null ? "" : g === 1 ? t("эр") : t("эм"));

/** Tone → CSS variable of its foreground colour. */
export const toneVar = (t: Tone) => (t === "bad" ? "--bad" : t === "warn" ? "--warn" : t === "ok" ? "--ok" : "--mut");
export const toneText: Record<Tone, string> = { bad: "text-bad", warn: "text-warn", ok: "text-ok", none: "text-mut" };
