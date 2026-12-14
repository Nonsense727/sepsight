// Record replay ("Түүх"): rewatch a patient's stay hour by hour, the same dashboard as it looked then.
import { useEffect } from "react";
import { History, Pause, Play, Radio } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Slider } from "@/components/ui/slider";
import { fmt } from "@/lib/format";
import { t } from "@/lib/i18n";
import type { PatientDetail } from "@/lib/types";
import { useDash } from "@/state";

/** The record as it stood at the end of hour h (scores, vitals and alerts after it removed). */
export function cut(f: PatientDetail, h: number): PatientDetail {
  const tEnd = new Date(f.first_ts).getTime() + (h + 1) * 3600e3;
  const series: PatientDetail["series"] = {};
  for (const [k, o] of Object.entries(f.series)) series[k] = Object.fromEntries(Object.entries(o).filter(([x]) => +x <= h));
  return {
    ...f, series, forecast: null,
    scores: f.scores.filter((x) => x.hour <= h),
    alerts: f.alerts.filter((a) => (a.hour != null ? a.hour <= h : new Date(a.ts).getTime() < tEnd)),
    notes: f.notes?.filter((n) => n.hour <= h),
  };
}

export const rpRange = (f: PatientDetail): [number, number] => {
  const hs = f.scores.map((x) => x.hour);
  return [Math.min(...hs), Math.max(...hs)];
};

export function ReplayBar({ full }: { full: PatientDetail | undefined }) {
  const { rp, setRp } = useDash();
  const ok = !!rp && !!full?.scores.length && full.patient?.pid === rp.pid;
  const [lo, hi] = ok ? rpRange(full!) : [0, 0];

  // play: a smooth playhead (fractional hour, ~30 frames/s) so the charts glide instead of jumping an hour at a time
  useEffect(() => {
    if (!rp?.playing) return;
    let raf = 0;
    let last = performance.now();
    const step = (now: number) => {
      const dt = now - last;
      if (dt >= 33) {
        last = now; // a hidden tab pauses frames: cap the step so it never leaps hours on return
        setRp((r) => (!r || !r.playing ? r : r.h >= hi ? { ...r, h: hi, playing: false } : { ...r, h: Math.min(hi, r.h + (Math.min(dt, 100) / 1000) * r.speed) }));
      }
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [rp?.playing, hi, setRp]);

  if (!ok || !rp) return null;
  const t0 = new Date(full!.first_ts).getTime();
  const at = (h: number) => fmt(new Date(t0 + h * 3600e3));
  const setH = (h: number) => setRp((r) => r && { ...r, h: Math.max(lo, Math.min(hi, h)) });

  return (
    <Card className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3.5 gap-y-2.5 border-warn/50 bg-warnbg px-4 py-3">
      <div className="flex items-center gap-2 font-semibold">
        <History className="text-warn" />{t("Түүх")} <b className="num font-display text-lg">{at(rp.h)}</b>
        <span className="src font-normal">{t("{a} / {b} цаг", { a: Math.floor(rp.h) - lo, b: hi - lo })}</span>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <Button size="sm" onClick={() => setRp((r) => r && (r.playing ? { ...r, playing: false } : { ...r, playing: true, h: r.h >= hi ? lo : r.h }))}>
          {rp.playing ? <><Pause />{t("Зогсоох")}</> : <><Play />{t("Тоглуулах")}</>}
        </Button>
        <select
          aria-label={t("Хурд")}
          className="min-h-[30px] rounded-lg border border-line bg-sf px-2 text-xs"
          value={rp.speed}
          onChange={(e) => setRp((r) => r && { ...r, speed: +e.target.value })}
        >
          {[1, 2, 4].map((v) => <option key={v} value={v}>{t("{n} ц/сек", { n: v })}</option>)}
        </select>
        <Button size="sm" variant="default" onClick={() => setRp(null)}><Radio />{t("Шууд руу буцах")}</Button>
      </div>
      <Slider
        className="col-span-2"
        aria-label={t("Түүхийн цаг")}
        min={lo}
        max={Math.max(hi, lo + 1)}
        step={1}
        value={[Math.round(rp.h)]}
        onValueChange={([v]) => {
          setRp((r) => r && { ...r, playing: false });
          setH(v);
        }}
      />
      <div className="col-span-2 -mt-1.5 flex justify-between text-[11px] text-mut"><span>{at(lo)}</span><span>{at(hi)}</span></div>
    </Card>
  );
}
