// Six vital tiles in ABCDE order (Resp, SpO2, BP, HR, Temp, Lactate), each with the last value, NEWS2
// sub-score, change since the previous value, a 12 h sparkline over the normal band and how old it is.
import {
  Activity, ArrowDownRight, ArrowUpRight, Brain, ClockAlert, Droplets, FlaskConical, HeartPulse, Thermometer, TriangleAlert, Wind,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { css } from "@/lib/css";
import { t } from "@/lib/i18n";
import type { PatientDetail } from "@/lib/types";
import { cn } from "@/lib/utils";
import { VitalSpark } from "./Sparkline";

type Vt = [key: string, name: string, unit: string, colVar: string, icon: typeof Wind, part: string | null, band: [number, number], norm: string];
const VT: Vt[] = [
  ["Resp", "Амьсгал", "/мин", "--rr", Wind, "Resp", [12, 20], "хэвийн 12–20"],
  ["O2Sat", "SpO2", "%", "--spo2", Droplets, "O2Sat", [96, 100], "хэвийн ≥96"],
  ["BP", "Даралт", "мм МУБ", "--bp", Activity, "SBP", [111, 140], "сист. 111–219"],
  ["HR", "Пульс", "/мин", "--hr", HeartPulse, "HR", [51, 90], "хэвийн 51–90"],
  ["Temp", "Хэм", "°C", "--temp", Thermometer, "Temp", [36.1, 38], "хэвийн 36.1–38.0"],
  ["Lactate", "Лактат", "ммоль/л", "--lab", FlaskConical, null, [0.5, 2], "хэвийн <2"],
];

/** Last hour with a value strictly before `beforeH`. */
const lastIn = (o: Record<string, number> | undefined, beforeH: number) => {
  const hs = Object.keys(o || {}).map(Number).filter((h) => h < beforeH);
  return hs.length ? Math.max(...hs) : null;
};

export function VitalTiles({ D, maxH, ward, parts }: { D: PatientDetail; maxH: number; ward: boolean; parts: Record<string, number> }) {
  const H = [...Array(maxH + 1).keys()].slice(-12);
  const lastObs = (key: string) => {
    const o = D.series[key] || {};
    const h = lastIn(o, maxH + 1);
    return h == null ? null : o[h];
  };
  const avpu = lastObs("AVPU");
  const o2 = lastObs("SuppO2");
  return (
    <>
      <section className="grid grid-cols-3 gap-3 max-[1000px]:grid-cols-2 max-[520px]:grid-cols-1">
        {VT.map(([k, name, unit, col, Icon, part, band, norm]) => {
          const key = k === "BP" ? "SBP" : k;
          const src = D.series[key] || {};
          const h1 = lastIn(src, maxH + 1);
          const h0 = h1 == null ? null : lastIn(src, h1);
          const dec = k === "Temp" || k === "Lactate";
          const f = (v: number) => (dec ? (+v).toFixed(1) : String(Math.round(v)));
          let val = h1 == null ? null : f(src[h1]);
          if (k === "BP" && val != null && D.series.DBP?.[h1!] != null) val += `/${Math.round(D.series.DBP[h1!])}`;
          const dv = h1 != null && h0 != null ? src[h1] - src[h0] : null;
          const ago = h1 == null ? null : maxH - h1;
          const late = ward && k !== "Lactate" && ago != null && ago > 2;
          const sc = part ? parts[part] : undefined;
          return (
            <div key={k} className={cn("grid gap-1.5 rounded-xl border border-line bg-sf px-4 py-3.5 shadow-[0_1px_2px_rgb(16_24_40/0.04)]", sc != null && sc >= 3 && "border-bad/60 bg-badbg")}>
              <div className="flex items-center gap-1.5 text-[13px] font-semibold [&_svg.lucide]:size-4" style={{ color: `var(${col})` }}>
                <Icon />{t(name)}<span className="flex-1" />
                {sc != null && (
                  <Badge variant={sc >= 3 ? "bad" : sc >= 1 ? "warn" : "ok"} title={t("NEWS2 дэд оноо")}>
                    {sc >= 3 && <TriangleAlert />}NEWS {sc > 0 ? "+" + sc : "0"}
                  </Badge>
                )}
              </div>
              <div className="flex flex-wrap items-baseline gap-1.5">
                <span className="num text-[34px] leading-none tracking-tight" style={{ color: `var(${col})` }}>{val ?? "–"}</span>
                <span className="text-[13px] text-mut">{val != null ? t(unit) : t("хэмжээгүй")}</span>
                {dv != null && Math.abs(dv) >= 0.05 && (
                  <span className="ml-auto inline-flex items-center gap-0.5 text-xs tabular-nums text-mut [&_svg.lucide]:size-3.5">
                    {dv > 0 ? <ArrowUpRight /> : <ArrowDownRight />}
                    {dv > 0 ? "+" : ""}{dec ? dv.toFixed(1) : Math.round(dv)}
                  </span>
                )}
              </div>
              <VitalSpark src={src} hours={H} band={band} color={css(col)} />
              <div className="flex justify-between gap-2 text-[11px] text-mut">
                <span>{t(norm)}</span>
                <span className={cn("inline-flex items-center gap-1 [&_svg.lucide]:size-3.5", late && "font-semibold text-bad")}>
                  {ago == null ? "" : late ? <><ClockAlert />{t("{n} ц хоцорсон", { n: ago })}</> : ago === 0 ? t("энэ цагт") : t("{n} ц өмнө", { n: ago })}
                </span>
              </div>
            </div>
          );
        })}
      </section>
      <div className="-mt-1 flex flex-wrap gap-2">
        <span className="inline-flex items-center gap-1 rounded-md bg-sf px-2 py-1 text-xs text-mut ring-1 ring-line ring-inset [&_svg.lucide]:size-3.5">
          <Brain />{t("Ухаан")}: {avpu == null ? t("оруулаагүй") : avpu === 0 ? t("ухаантай (A)") : t("өөрчлөгдсөн")}
        </span>
        <span className="inline-flex items-center gap-1 rounded-md bg-sf px-2 py-1 text-xs text-mut ring-1 ring-line ring-inset [&_svg.lucide]:size-3.5">
          <Wind />{t("Нэмэлт O2")}: {o2 == null ? t("оруулаагүй") : o2 ? t("авч байна (+2)") : t("үгүй")}
        </span>
      </div>
    </>
  );
}
