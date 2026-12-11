// Patient detail: hero readouts, risk trend + NEWS2 charts (full width), explanation, ISBAR, vitals,
// SHAP drivers and the patient's alert history. In replay mode everything is drawn as of the chosen hour.
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  Activity, BellOff, CircleCheck, ClipboardPen, Clock, Flag, Gauge, History, Info, LogOut, Monitor, MousePointerClick,
  TrendingDown, TrendingUp, User,
} from "lucide-react";
import { toast } from "sonner";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { sim } from "@/lib/api";
import { fmt, hm, label, LVL, pct, riskCls, sexTxt, toneText } from "@/lib/format";
import type { PatientDetail as PD, PatientRow, Score } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useDash } from "@/state";
import { AlertItem } from "./AlertsFeed";
import { Empty } from "./BedBoard";
import { forecastPoints, NewsChart, RiskChart } from "./charts";
import { GenAiBox, TemplateText } from "./Explanation";
import { IsbarCard } from "./Isbar";
import { cut, ReplayBar, rpRange } from "./ReplayBar";
import { VitalTiles } from "./VitalTiles";

const TRUTH_KEY = "sepsight-truth";

const chip = "inline-flex items-center gap-1 rounded-md bg-sf2 px-2 py-0.5 text-xs text-mut";
const legend = "ml-auto flex flex-wrap gap-3 text-xs text-mut [&>span]:inline-flex [&>span]:items-center [&>span]:gap-1.5";
const h3 = "m-0 flex items-center gap-1.5 font-display text-base font-semibold";

/** Demo only: when did the real (PhysioNet Sepsis-3) onset come, and how early did the alerts fire. */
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
  if (!tr.septic)
    return (
      <div className="mt-2 flex items-start gap-2 rounded-lg bg-okbg px-3 py-2 text-[13px]">
        <CircleCheck className="mt-0.5" />
        <div><b className="font-semibold">Бодит: энэ өвчтөн сепсис болоогүй.</b> {ml.length ? `ML ${ml.length} удаа дохио өгсөн: эдгээр нь худал дохио.` : "ML дохио өгөөгүй: зөв."}</div>
      </div>
    );
  const H = tr.onset_hour ?? 0;
  const lead = (hs: number[], name: string) => {
    if (!hs.length) return <>{name} дохио {H <= now ? "гараагүй" : "хараахан гараагүй"}</>;
    const d = H - hs[0];
    return d >= 0 ? <>{name} дохио <b className="font-semibold">{d} цагийн өмнө</b> ({at(hs[0])})</> : <>{name} дохио эхэлснээс {-d} цагийн дараа</>;
  };
  const when = H <= now ? `${at(H)}-д эхэлсэн` : `${at(H)}-д эхэлнэ (одоогоос ${Math.round(H - now)} цагийн дараа)`;
  return (
    <div className="mt-2 flex items-start gap-2 rounded-lg bg-badbg px-3 py-2 text-[13px]">
      <Flag className="mt-0.5" />
      <div><b className="font-semibold">Бодит сепсис {when}.</b> {lead(ml, "ML")} · {lead(nw, "NEWS2 (дунд/өндөр)")}</div>
    </div>
  );
}

function Hero({ full, p, pid, s, prev, thr }: { full: PD; p: Partial<PatientRow>; pid: string; s: Score | undefined; prev: Score | undefined; thr: number }) {
  const { rp, simStatus, cloud, deselect, soon } = useDash();
  const [ask, setAsk] = useState(false);
  const dl = s && prev ? (s.risk - prev.risk) * 100 : null;
  const lv = s ? LVL[s.level] : null;
  const rc = riskCls(s?.risk, thr);
  const ward = p.mode === "ward";
  async function discharge() {
    const ok = await sim.discharge(pid).catch(() => false);
    toast(ok ? "Гаргалаа" : "Гаргаж чадсангүй");
    deselect();
    soon(800);
  }
  return (
    <Card className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3.5 px-[18px] py-4 max-[760px]:grid-cols-1">
      <div>
        <h1 className="m-0 font-display text-2xl font-bold">
          {p.bed || ""} <span className="src text-sm font-medium">{pid}</span>
        </h1>
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
          <span className={chip}>{ward ? <ClipboardPen /> : <Monitor />}{ward ? "Энгийн тасаг · 2 цаг тутам" : "ЭМТ · монитор"}</span>
          {p.age != null && <span className={chip}><User />{Math.round(p.age)} нас{p.gender != null ? ", " + sexTxt(p.gender) : ""}</span>}
          {ward && p.next_due && <span className={chip}><Clock />Дараагийн хэмжилт {hm(new Date(p.next_due))}</span>}
          <ReplayToggle full={full} pid={pid} />
          {simStatus?.enabled && !cloud && !rp && (
            <Button size="sm" onClick={() => setAsk(true)}><LogOut />Гаргах</Button>
          )}
        </div>
      </div>
      <div className="flex flex-wrap gap-2.5">
        <div className={cn("min-w-[132px] rounded-[10px] border border-line bg-sf2 px-3.5 py-2.5", rc === "bad" && "border-transparent bg-badbg", rc === "warn" && "border-transparent bg-warnbg")}>
          <div className="text-xs text-mut">Сепсисийн эрсдэл (ML)</div>
          <div className={cn("num text-[38px] leading-[1.05]", toneText[rc])}>{pct(s?.risk)}</div>
          <div className="flex items-center gap-1 text-xs text-mut">
            {dl == null ? "босго " + pct(thr) : <>{dl >= 0 ? <TrendingUp /> : <TrendingDown />}{dl >= 0 ? "+" : ""}{dl.toFixed(1)} пункт / 6ц</>}
          </div>
        </div>
        <div className={cn("min-w-[132px] rounded-[10px] border border-line bg-sf2 px-3.5 py-2.5", lv?.[1] === "bad" && "border-transparent bg-badbg", lv?.[1] === "warn" && "border-transparent bg-warnbg")}>
          <div className="text-xs text-mut">NEWS2</div>
          <div className={cn("num text-[38px] leading-[1.05]", toneText[lv ? lv[1] : "none"])}>{s ? s.news2 : "–"}</div>
          <div className="text-xs text-mut">{s ? (s.level === "none" ? "Эрсдэлгүй" : lv![0] + " эрсдэл") : ""}</div>
        </div>
      </div>
      <AlertDialog open={ask} onOpenChange={setAsk}>
        <AlertDialogContent>
          <AlertDialogTitle>Гаргах</AlertDialogTitle>
          <AlertDialogDescription>{pid} өвчтөнийг гаргах уу? Ор суллагдана.</AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>Болих</AlertDialogCancel>
            <AlertDialogAction onClick={discharge}><LogOut />Гаргах</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Card>
  );
}

function ReplayToggle({ full, pid }: { full: PD; pid: string }) {
  const { rp, setRp } = useDash();
  return (
    <Button
      size="sm"
      onClick={() => {
        if (rp) return setRp(null);
        if (!full.scores.length) return void toast("Түүх хараахан алга");
        const [lo, hi] = rpRange(full);
        setRp({ pid, h: Math.max(lo, hi - 24), playing: false, speed: 2 });
      }}
    >
      <History />{rp ? "Түүхийг хаах" : "Түүх"}
    </Button>
  );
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
      <main className="grid gap-3.5">
        <Card>
          {!sel && tabEmpty ? <Empty>Энэ хэсэгт өвчтөн алга.</Empty> : <Empty icon={<MousePointerClick />}>Зүүн талаас өвчтөн сонгоно уу.</Empty>}
        </Card>
      </main>
    );

  const pid = String(full.patient?.pid ?? sel);
  const replay = !!rp && rp.pid === pid;
  const D = replay ? cut(full, rp!.h) : full;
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
    <main className="grid gap-3.5">
      <ReplayBar full={full} />
      <Hero full={full} p={p} pid={pid} s={s} prev={prev} thr={S.threshold} />

      <Card className="px-3.5 py-3">
        <div className="mb-2 flex flex-wrap items-center gap-2.5">
          <h3 className={h3}><Activity />Эрсдэлийн чиг (ML)</h3>
          <span className="src">сүүлийн 6 цаг · дараагийн 6 цаг</span>
          {D.truth && (
            <label
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-dashed border-bad px-2.5 py-0.5 text-xs font-semibold text-bad"
              title="Зөвхөн демо: PhysioNet-ийн бодит Sepsis-3 эхлэл. Загварт харагддаггүй."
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
              Бодит сепсис (демо)
            </label>
          )}
          <span className={legend}>
            <span><i className="sw" style={{ background: "var(--acc)" }} />эрсдэл</span>
            <span><i className="sw d" />дохионы босго</span>
            <span><i className="sw c" />ML дохио</span>
            <span><i className="sw" style={{ background: "none", borderTop: "2px dashed var(--acc)", height: 0 }} />таамаг</span>
            <span><i className="sw f" />80% хүрээ</span>
          </span>
        </div>
        <div className="relative h-80">
          <RiskChart scores={D.scores} t0={t0} nowH={nowH} replay={replay} truth={truthH} mlHours={mlHours} thr={S.threshold} fc={fc} />
        </div>
        {truthOn && <TruthBox D={D} now={nowH} />}
        <div className="mt-2 flex items-start gap-1.5 text-xs text-mut">
          <Info className="mt-px" />
          <span>
            Одоогийн оноо = <b>дараагийн 6 цагт</b> сепсисийн шалгуур хангагдах магадлал. Тасархай шугам, сүүдэр: тусдаа ML загварын дараагийн 6 цагийн таамаг ба 80% хүрээ. B эмнэлгийн 10,000 өвчтөн дээр "одоогийн түвшиндээ үлдэнэ" гэснээс 7–18% нарийн, эрсдэл мэдэгдэхүйц өөрчлөгдөхөд чиглэлийг 64–72% зөв таасан. Зөвхөн график, дохионд ашиглагддаггүй. LightGBM; хэвтсэн хугацааг (ICULOS) өгөгдлийн артефакт тул тооцдоггүй. Сургалтад ороогүй эмнэлэг дээр AUROC 0.787 (артефактгүй цаг дээр 0.760). Оноо калибровкгүй, онош биш.
          </span>
        </div>
      </Card>

      <Card className="px-3.5 py-3">
        <div className="mb-2 flex flex-wrap items-center gap-2.5">
          <h3 className={h3}><Gauge />NEWS2 оноо</h3>
          <span className="src">эмнэлгийн хүснэгтийн дүрмээр</span>
          <span className={legend}>
            <span><i className="sw" style={{ background: "var(--ok)" }} />0–4</span>
            <span><i className="sw" style={{ background: "var(--warn)" }} />5–6 / нэг үзүүлэлт 3</span>
            <span><i className="sw" style={{ background: "var(--bad)" }} />≥7</span>
            {ward && <span><i className="sw d" style={{ borderColor: "var(--acc)" }} />дараагийн хэмжилт</span>}
          </span>
        </div>
        <div className="relative h-[210px]">
          <NewsChart scores={D.scores} t0={t0} nowH={nowH} replay={replay} truth={truthH} due={dueH} ward={ward} />
        </div>
      </Card>

      <Card className="px-3.5 py-3">
        <div className="leading-relaxed"><TemplateText s={s} thr={S.threshold} /></div>
        {replay
          ? <div className="src mt-2">Түүхийн горим: тэр цагийн оноо, хэмжилтийг харуулж байна. GenAI тайлбар шууд горимд гарна.</div>
          : <GenAiBox pid={pid} s={s} firstTs={D.first_ts} />}
      </Card>

      {!cloud && !replay && <Card className="px-3.5 py-3"><IsbarCard pid={pid} /></Card>}

      <VitalTiles D={D} maxH={maxH} ward={ward} parts={s?.news?.parts || {}} />

      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,340px),1fr))] gap-3.5">
        <Card className="px-3.5 py-3">
          <h3 className="m-0 mb-2.5 text-[13px] font-semibold">
            Эрсдэлд нөлөөлж буй шинж (SHAP) · <span className="text-ok">← бууруулсан</span> | <span className="text-bad">өсгөсөн →</span>
          </h3>
          <ul className="m-0 grid list-none gap-2 p-0">
            {(s?.drivers || []).map((d) => {
              const w = Math.max(4, (Math.abs(d.shap) / mx) * 50);
              return (
                <li key={d.feature} className="grid grid-cols-[minmax(0,1fr)_150px] items-center gap-2.5">
                  <span className="text-[13px]">{label(d.feature)}<small className="block text-xs text-mut">утга: {d.value == null ? "хэмжээгүй" : String(d.value)}</small></span>
                  <span className="relative h-2.5 bg-[linear-gradient(var(--line),var(--line))] bg-[length:1px_100%] bg-center bg-no-repeat">
                    <i className={cn("absolute top-0 h-2.5 rounded-[3px]", d.shap > 0 ? "left-1/2 bg-bad" : "right-1/2 bg-ok")} style={{ width: `${w}%` }} />
                  </span>
                </li>
              );
            })}
          </ul>
        </Card>
        <Card>
          <CardHeader><History /><CardTitle>Энэ өвчтөний дохио</CardTitle></CardHeader>
          {D.alerts.length ? [...D.alerts].reverse().slice(0, 30).map((a) => (
            <AlertItem key={a.id} a={a}>
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-mut">
                <span>{fmt(a.ts)}</span><span>{a.status === "open" ? "нээлттэй" : "танилцсан"}</span>
              </div>
            </AlertItem>
          )) : <Empty icon={<BellOff />}>Дохио гараагүй</Empty>}
        </Card>
      </div>
    </main>
  );
}
