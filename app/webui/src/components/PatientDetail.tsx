// Patient detail: hero readouts, risk trend + NEWS2 charts (full width), vitals, explanation with SHAP
// drivers, the patient's alerts and the ISBAR report. In replay mode everything is drawn as of the chosen hour.
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  Activity, BellOff, CircleCheck, ClipboardPen, Clock, Flag, Gauge, History, Info, LogOut, Monitor, MousePointerClick, NotebookPen,
  Sparkles, TrendingDown, TrendingUp, User,
} from "lucide-react";
import { toast } from "sonner";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle, SectionHead } from "@/components/ui/card";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { sim } from "@/lib/api";
import { t } from "@/lib/i18n";
import { fmt, hm, label, LVL, pct, riskCls, sexTxt, status, toneText } from "@/lib/format";
import type { PatientDetail as PD, PatientRow, Score } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useDash } from "@/state";
import { AlertItem } from "./AlertsFeed";
import { Empty } from "./BedBoard";
import { forecastPoints, NewsChart, RiskChart } from "./charts";
import { GenAiBox } from "./Explanation";
import { IsbarCard } from "./Isbar";
import { cut, ReplayBar, rpRange } from "./ReplayBar";
import { StatusPill } from "./Status";
import { VitalTiles } from "./VitalTiles";

const TRUTH_KEY = "sepsight-truth";

const chip = "inline-flex items-center gap-1 rounded-md bg-sf2 px-2 py-1 text-xs text-mut ring-1 ring-line ring-inset [&_svg.lucide]:size-3.5";
const legend = "flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-mut [&>span]:inline-flex [&>span]:items-center [&>span]:gap-1.5";

/** Demo only: when the real (PhysioNet Sepsis-3) onset came, and how early the alerts fired. */
function TruthBox({ D, now }: { D: PD; now: number }) {
  const tr = D.truth;
  if (!tr) return null;
  const t0 = new Date(D.first_ts).getTime();
  const at = (h: number) => hm(new Date(t0 + h * 3600e3));
  // only medium / high NEWS2 alerts count as an alert here
  const first = (k: string) =>
    D.alerts.filter((a) => a.kind === k && a.hour != null && (k !== "news2" || a.level === "medium" || a.level === "high"))
      .map((a) => a.hour!).sort((a, b) => a - b);
  const ml = first("ml");
  const nw = first("news2");
  const box = "mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg px-3 py-2 text-[13px] [&_svg.lucide]:size-4";
  if (!tr.septic)
    return (
      <div className={cn(box, "bg-okbg")}>
        <span className="inline-flex items-center gap-1.5 font-semibold text-ok"><CircleCheck />{t("Сепсис болоогүй")}</span>
        <span>{ml.length ? t("ML: {n} худал дохио", { n: ml.length }) : t("ML: дохиогүй")}</span>
      </div>
    );
  const H = tr.onset_hour ?? 0;
  const lead = (hs: number[], name: string) => {
    if (!hs.length) return <span>{name}: {H <= now ? t("дохиогүй") : t("дохио алга")}</span>;
    const d = H - hs[0];
    return d >= 0
      ? <span>{name}: <b className="font-semibold">{t("{n} ц эрт", { n: d })}</b> ({at(hs[0])})</span>
      : <span>{name}: {t("{n} ц хожуу", { n: -d })}</span>;
  };
  return (
    <div className={cn(box, "bg-badbg")}>
      <span className="inline-flex items-center gap-1.5 font-semibold text-bad">
        <Flag />{t("Сепсис {a}", { a: at(H) })}{H > now ? " " + t("({n} ц дараа)", { n: Math.round(H - now) }) : ""}
      </span>
      {lead(ml, "ML")}
      {lead(nw, t("NEWS2 дунд+"))}
    </div>
  );
}

function Kpi({ cap, value, tone, foot }: { cap: string; value: React.ReactNode; tone: "bad" | "warn" | "ok" | "none"; foot: React.ReactNode }) {
  return (
    <div className={cn("min-w-[136px] rounded-lg bg-sf2 px-4 py-3 ring-1 ring-line ring-inset", tone === "bad" && "bg-badbg ring-bad/30", tone === "warn" && "bg-warnbg ring-warn/30")}>
      <div className="cap">{cap}</div>
      <div className={cn("num mt-0.5 text-[40px] leading-none tracking-tight", toneText[tone])}>{value}</div>
      <div className="mt-1.5 flex items-center gap-1 text-xs text-mut [&_svg.lucide]:size-3.5">{foot}</div>
    </div>
  );
}

function Hero({ full, p, pid, s, prev, thr }: { full: PD; p: Partial<PatientRow>; pid: string; s: Score | undefined; prev: Score | undefined; thr: number }) {
  const { rp, setRp, simStatus, cloud, deselect, soon } = useDash();
  const [ask, setAsk] = useState(false);
  const dl = s && prev ? (s.risk - prev.risk) * 100 : null;
  const lv = s ? LVL[s.level] : null;
  const rc = riskCls(s?.risk, thr);
  const ward = p.mode === "ward";
  const st = s ? status({ score: s } as PatientRow, thr) : null;
  async function discharge() {
    const ok = await sim.discharge(pid).catch(() => false);
    toast(ok ? t("Гаргалаа") : t("Гаргаж чадсангүй"));
    deselect();
    soon(800);
  }
  return (
    <Card className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-5 p-5 max-[760px]:grid-cols-1">
      <div className="grid gap-3">
        <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
          <h1 className="m-0 font-display text-[28px] font-bold leading-none tracking-tight">{p.bed || ""}</h1>
          <span className="text-sm font-medium text-mut">{pid}</span>
          {st && <StatusPill st={st} className="self-center" />}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <span className={chip}>{ward ? <ClipboardPen /> : <Monitor />}{ward ? t("Тасаг · 2 ц тутам") : t("ЭМТ · монитор")}</span>
          {p.age != null && <span className={chip}><User />{t("{n} нас", { n: Math.round(p.age) })}{p.gender != null ? ", " + sexTxt(p.gender) : ""}</span>}
          {ward && p.next_due && <span className={chip}><Clock />{t("Хэмжилт {a}", { a: hm(new Date(p.next_due)) })}</span>}
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Button
            size="sm"
            onClick={() => {
              if (rp) return setRp(null);
              if (!full.scores.length) return void toast(t("Түүх хараахан алга"));
              const [lo, hi] = rpRange(full);
              setRp({ pid, h: Math.max(lo, hi - 24), playing: false, speed: 2 });
            }}
          >
            <History />{rp ? t("Түүхийг хаах") : t("Түүх")}
          </Button>
          {simStatus?.enabled && !cloud && !rp && (
            <Button size="sm" variant="ghost" className="text-mut hover:text-ink" onClick={() => setAsk(true)}><LogOut />{t("Гаргах")}</Button>
          )}
        </div>
      </div>
      <div className="flex flex-wrap gap-2.5">
        <Kpi
          cap={t("Эрсдэл · ML")}
          value={pct(s?.risk)}
          tone={rc}
          foot={dl == null ? <>{t("босго {p}", { p: pct(thr) })}</> : <>{dl >= 0 ? <TrendingUp /> : <TrendingDown />}{t("{d} / 6ц", { d: (dl >= 0 ? "+" : "") + dl.toFixed(1) })}</>}
        />
        <Kpi
          cap="NEWS2"
          value={s ? s.news2 : "–"}
          tone={lv ? (lv[1] === "ok" ? "none" : lv[1]) : "none"}
          foot={s ? (s.level === "none" ? t("Эрсдэлгүй") : t("{l} эрсдэл", { l: t(lv![0]) })) : ""}
        />
      </div>
      <AlertDialog open={ask} onOpenChange={setAsk}>
        <AlertDialogContent>
          <AlertDialogTitle>{t("Гаргах")}</AlertDialogTitle>
          <AlertDialogDescription>{t("{pid} өвчтөнийг гаргах уу? Ор суллагдана.", { pid })}</AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("Болих")}</AlertDialogCancel>
            <AlertDialogAction onClick={discharge}><LogOut />{t("Гаргах")}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}

function RiskInfo() {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" aria-label={t("Тайлбар")} className="grid size-6 cursor-pointer place-items-center rounded-md text-mut hover:bg-sf2 hover:text-ink [&_svg.lucide]:size-4">
          <Info />
        </button>
      </PopoverTrigger>
      <PopoverContent>
        <ul className="m-0 grid list-none gap-1.5 p-0">
          <li><b className="font-semibold">{t("Оноо")}</b>{t(": дараагийн 6 цагт сепсисийн шалгуур хангагдах магадлал (LightGBM).")}</li>
          <li><b className="font-semibold">{t("Тасархай шугам")}</b>{t(": 6 цагийн таамаг, сүүдэр нь 80% хүрээ. Зөвхөн график.")}</li>
          <li><b className="font-semibold">{t("Шалгалт")}</b>{t(": сургалтад ороогүй эмнэлэгт AUROC 0.787. Калибровкгүй.")}</li>
        </ul>
      </PopoverContent>
    </Popover>
  );
}

/** Replay: the risk line grows smoothly to the fractional playhead (linear between the two hourly scores). */
function glide(all: Score[], h: number, upto: Score[]): Score[] {
  const a = upto.at(-1);
  const b = all.find((x) => a && x.hour > a.hour);
  if (!a || !b || h <= a.hour) return upto;
  const f = Math.min(1, (h - a.hour) / (b.hour - a.hour));
  return [...upto, { ...a, hour: h, risk: a.risk + (b.risk - a.risk) * f }];
}

export function PatientDetail() {
  const { api, S, sel, rp, cloud, tabEmpty } = useDash();
  const [truthOn, setTruthOn] = useState(() => localStorage.getItem(TRUTH_KEY) === "1");
  const q = useQuery({
    queryKey: ["patient", sel],
    queryFn: () => api.patient(sel!),
    enabled: !!sel,
    placeholderData: keepPreviousData, // keep the last patient on screen until the next one is read
  });
  const full = q.data ?? undefined;

  if (!sel || !full)
    return (
      <main className="grid gap-4">
        <Card>
          {!sel && tabEmpty ? <Empty>{t("Өвчтөн алга")}</Empty> : <Empty icon={<MousePointerClick />}>{t("Өвчтөн сонгоно уу")}</Empty>}
        </Card>
      </main>
    );

  const pid = String(full.patient?.pid ?? sel);
  const replay = !!rp && rp.pid === pid;
  const D = replay ? cut(full, Math.floor(rp!.h)) : full;
  const p: Partial<PatientRow> = S.patients.find((x) => x.pid === pid) || {};
  const s = D.scores.at(-1);
  const t0 = new Date(D.first_ts).getTime();
  const maxH = Math.max(0, ...D.scores.map((x) => x.hour), ...Object.values(D.series).flatMap((o) => Object.keys(o).map(Number)));
  const prev = s ? [...D.scores].reverse().find((x) => x.hour <= s.hour - 6) : undefined;
  // the chart window is anchored at the gateway clock: it moves only when data arrives
  const simNowH = S.clock == null ? Math.max(0, ...D.scores.map((x) => x.hour)) : (new Date(S.clock).getTime() - t0) / 3600e3;
  const nowH = replay ? rp!.h : simNowH;
  const ward = p.mode === "ward";
  const dueH = !replay && ward && p.next_due ? (new Date(p.next_due).getTime() - t0) / 3600e3 : null;
  const truthH = truthOn ? D.truth?.onset_hour ?? null : null;
  const mlHours = new Set(D.alerts.filter((a) => a.kind === "ml").map((a) => a.hour));
  // forecast stored with each score: in replay the curve is the one the nurse saw at that hour
  const fc = forecastPoints(s, s?.forecast?.length ? { from_hour: s.hour, points: s.forecast } : replay ? null : D.forecast);
  const mx = Math.max(1e-9, ...(s?.drivers || []).map((d) => Math.abs(d.shap)));

  return (
    <>
    <main className="grid min-w-0 gap-4">
      <ReplayBar full={full} />
      <Hero full={full} p={p} pid={pid} s={s} prev={prev} thr={S.threshold} />

      <Card className="p-4">
        <SectionHead
          icon={<Activity />}
          title={<>{t("Эрсдэлийн чиг")} <RiskInfo /></>}
        >
          {D.truth && (
            <label
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-dashed border-bad/60 px-2.5 py-0.5 text-xs font-semibold text-bad"
              title={t("Демо: PhysioNet-ийн Sepsis-3 эхлэл")}
            >
              <input
                type="checkbox"
                className="m-0 accent-[var(--bad)]"
                checked={truthOn}
                onChange={(e) => {
                  setTruthOn(e.target.checked);
                  localStorage.setItem(TRUTH_KEY, e.target.checked ? "1" : "0");
                }}
              />
              {t("Бодит сепсис (демо)")}
            </label>
          )}
          <span className={legend}>
            <span><i className="sw" style={{ background: "var(--acc)" }} />{t("эрсдэл")}</span>
            <span><i className="sw d" />{t("босго")}</span>
            <span><i className="sw c" />{t("ML дохио")}</span>
            <span><i className="sw" style={{ background: "none", borderTop: "2px dashed var(--acc)", height: 0 }} />{t("таамаг")}</span>
            <span><i className="sw f" />80%</span>
          </span>
        </SectionHead>
        <div className="relative h-80">
          <RiskChart scores={replay ? glide(full.scores, rp!.h, D.scores) : D.scores} t0={t0} nowH={nowH} replay={replay} truth={truthH} mlHours={mlHours} thr={S.threshold} fc={fc} />
        </div>
        {truthOn && <TruthBox D={D} now={nowH} />}
      </Card>

      <Card className="p-4">
        <SectionHead icon={<Gauge />} title="NEWS2">
          <span className={legend}>
            <span><i className="sw" style={{ background: "var(--ok)" }} />0–4</span>
            <span><i className="sw" style={{ background: "var(--warn)" }} />{t("5–6 · ганц 3")}</span>
            <span><i className="sw" style={{ background: "var(--bad)" }} />≥7</span>
            {ward && <span><i className="sw d" style={{ borderColor: "var(--acc)" }} />{t("дараагийн хэмжилт")}</span>}
          </span>
        </SectionHead>
        <div className="relative h-[200px]">
          <NewsChart scores={D.scores} t0={t0} nowH={nowH} replay={replay} truth={truthH} due={dueH} ward={ward} />
        </div>
      </Card>

      <VitalTiles D={D} maxH={maxH} ward={ward} parts={s?.news?.parts || {}} />
      {!cloud && !replay && <Card className="p-4"><IsbarCard pid={pid} /></Card>}

    </main>
    <aside className="grid gap-4 max-[1180px]:col-start-2 max-[760px]:col-auto">
        <Card>
          <CardHeader><History className="text-mut" /><CardTitle>{t("Энэ өвчтөний дохио")}</CardTitle></CardHeader>
          <div className="max-h-[360px] overflow-auto">
            {D.alerts.length ? [...D.alerts].reverse().slice(0, 30).map((a) => (
              <AlertItem key={a.id} a={a} meta={<span>{a.status === "open" ? t("нээлттэй") : t("танилцсан")}</span>} />
            )) : <Empty icon={<BellOff />}>{t("Дохио алга")}</Empty>}
          </div>
        </Card>
        <Card>
          <CardHeader><NotebookPen className="text-mut" /><CardTitle>{t("Тэмдэглэл")}</CardTitle></CardHeader>
          <div className="max-h-[320px] overflow-auto">
            {D.notes?.length ? [...D.notes].reverse().map((n) => (
              <div key={n.id} className="border-b border-line px-4 py-3 last:border-b-0">
                <div className="mb-0.5 text-[11px] tabular-nums text-mut">{fmt(n.ts)}</div>
                <div className="whitespace-pre-wrap text-[13px] leading-snug">{n.text}</div>
              </div>
            )) : <Empty icon={<NotebookPen />}>{t("Тэмдэглэл алга")}</Empty>}
          </div>
        </Card>
        <Card className="p-4">
          <SectionHead icon={<Sparkles />} title={t("Тайлбар")} />
          {replay
            ? <div className="rounded-lg bg-sf2 px-3 py-2.5 text-[13px] text-mut">{t("GenAI тайлбар зөвхөн шууд горимд.")}</div>
            : <GenAiBox pid={pid} s={s} firstTs={D.first_ts} />}
          <div className="mt-4 mb-2 flex items-center gap-2 text-xs text-mut">
            <span className="cap">{t("Нөлөөлсөн шинж")}</span>
            <span className="ml-auto"><span className="text-ok">{t("← бууруулсан")}</span> · <span className="text-bad">{t("өсгөсөн →")}</span></span>
          </div>
          <ul className="m-0 grid list-none gap-2 p-0">
            {(s?.drivers || []).map((d) => {
              const w = Math.max(4, (Math.abs(d.shap) / mx) * 50);
              return (
                <li key={d.feature} className="grid grid-cols-[minmax(0,1fr)_140px] items-center gap-3">
                  <span className="text-[13px] leading-tight">{label(d.feature)}<small className="block text-[11px] text-mut">{d.value == null ? t("хэмжээгүй") : String(d.value)}</small></span>
                  <span className="relative h-2 rounded-full bg-sf2">
                    <span className="absolute inset-y-[-3px] left-1/2 w-px bg-line" />
                    <i className={cn("absolute top-0 h-2 rounded-full", d.shap > 0 ? "left-1/2 bg-bad" : "right-1/2 bg-ok")} style={{ width: `${w}%` }} />
                  </span>
                </li>
              );
            })}
          </ul>
        </Card>
    </aside>
    </>
  );
}
