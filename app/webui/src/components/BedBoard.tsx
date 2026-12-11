// Left panel "Орнууд": ICU / ward tabs, status summary and the bed rows (worst first).
import { BedDouble, ClipboardPen, ClipboardX, Clock, ClockAlert, Monitor, MonitorOff, TriangleAlert, UserPlus } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { css } from "@/lib/css";
import { hm, LVL, pct, riskCls, sexTxt, sortBeds, status, toneText, unitOf } from "@/lib/format";
import type { PatientRow, Unit } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useDash } from "@/state";
import { RiskSpark } from "./Sparkline";

function Due({ p, clock }: { p: PatientRow; clock: string | null }) {
  if (p.mode !== "ward") return <span className="inline-flex items-center gap-1"><Monitor />монитор</span>;
  if (!p.next_due || !clock) return null;
  const late = (new Date(clock).getTime() - new Date(p.next_due).getTime()) / 60000;
  return late > 0
    ? <span className="inline-flex items-center gap-1 font-semibold text-bad"><ClockAlert />{Math.round(late)} мин хоцорсон</span>
    : <span className="inline-flex items-center gap-1"><Clock />{hm(new Date(p.next_due))}</span>;
}

function BedRow({ p }: { p: PatientRow }) {
  const { S, sel, select } = useDash();
  const s = p.score;
  const st = status(p, S.threshold);
  const rc = riskCls(s?.risk, S.threshold);
  const l = s ? LVL[s.level] : null;
  const on = p.pid === sel;
  return (
    <button
      type="button"
      data-pid={p.pid}
      aria-pressed={on}
      // select on pointerdown: a live refresh between press and release must not swallow the click
      onPointerDown={(e) => e.button === 0 && select(p.pid)}
      onClick={() => select(p.pid)}
      className={cn(
        "grid w-full cursor-pointer grid-cols-[44px_minmax(0,1fr)_84px_62px] items-center gap-x-2.5 gap-y-1 rounded-[10px] border border-l-4 border-line border-l-transparent bg-sf py-2.5 pl-3 pr-2.5 text-left hover:border-mut",
        st === "bad" && "border-l-bad",
        st === "warn" && "border-l-warn",
        on && "border-acc bg-accbg hover:border-acc",
        on && st === "bad" && "border-l-bad",
        on && st === "warn" && "border-l-warn",
      )}
    >
      <span className="num text-[22px] leading-none">
        {(p.bed || "").replace(/\D/g, "") || "—"}
        <small className="mt-1 block font-sans text-[10px] font-medium tracking-[.2px] text-mut">{p.mode === "ward" ? "ТАСАГ" : "ЭМТ"}</small>
      </span>
      <span>
        <span className="block truncate text-[13px] font-semibold">{p.pid}</span>
        <span className="flex flex-wrap items-center gap-2 text-xs text-mut">
          {p.age != null ? `${Math.round(p.age)} нас` : ""}
          {p.gender != null ? " · " + sexTxt(p.gender) : ""}
        </span>
        <span className="flex flex-wrap items-center gap-2 text-xs text-mut">
          <Due p={p} clock={S.clock} />
          {p.open_alerts > 0 && <span className="inline-flex items-center gap-0.5 font-semibold text-bad"><TriangleAlert />{p.open_alerts}</span>}
        </span>
      </span>
      <span>
        <RiskSpark vals={p.risk_hist || []} w={84} h={30} color={css(rc === "bad" ? "--bad" : rc === "warn" ? "--warn" : "--acc")} thr={S.threshold} />
      </span>
      <span className="text-right">
        <span className={cn("num block text-[19px] leading-[1.1]", toneText[rc])}>{pct(s?.risk)}</span>
        <Badge variant={l ? l[1] : "none"}>N {s ? s.news2 : "–"}</Badge>
      </span>
    </button>
  );
}

export function BedBoard({ onAdmit, error }: { onAdmit: () => void; error?: string | null }) {
  const { S, loaded, tab, chooseTab, simStatus, cloud } = useDash();
  const all = sortBeds(S.patients, S.threshold);
  const ps = all.filter((p) => unitOf(p) === tab);
  const n = { bad: 0, warn: 0, ok: 0 };
  ps.forEach((p) => n[status(p, S.threshold)]++);
  const count = (u: Unit) => {
    const xs = all.filter((p) => unitOf(p) === u);
    const b = xs.filter((p) => status(p, S.threshold) === "bad").length;
    return <>{xs.length}{b ? <> · <span className="text-bad">{b}</span></> : null}</>;
  };
  const tabN = "rounded-full bg-sf px-1.5 py-px text-[11px] text-mut";
  return (
    <Card className="self-start">
      <CardHeader>
        <BedDouble />
        <CardTitle>Орнууд</CardTitle>
        <span className="text-xs text-mut">{all.length ? `${all.length} өвчтөн` : ""}</span>
        {simStatus?.enabled && !cloud && (
          <Button size="sm" className="ml-auto" onClick={onAdmit}><UserPlus />Хүлээн авах</Button>
        )}
      </CardHeader>
      <Tabs value={tab} onValueChange={(v) => chooseTab(v as Unit)}>
        <TabsList className="px-2.5 pt-2.5">
          <TabsTrigger value="icu"><Monitor />ЭМТ · монитор<span className={tabN}>{count("icu")}</span></TabsTrigger>
          <TabsTrigger value="ward"><ClipboardPen />Тасаг · гараар<span className={tabN}>{count("ward")}</span></TabsTrigger>
        </TabsList>
      </Tabs>
      {ps.length > 0 && (
        <div className="flex flex-wrap gap-1.5 px-3.5 pt-2.5">
          <Badge variant="bad">Анхаарах {n.bad}</Badge>
          <Badge variant="warn">Ажиглах {n.warn}</Badge>
          <Badge variant="ok">Тогтвортой {n.ok}</Badge>
        </div>
      )}
      <div className="grid gap-1.5 p-2.5">
        {error ? (
          <Empty>Үүлтэй холбогдож чадсангүй: {error}</Empty>
        ) : !loaded ? (
          <Empty icon={<MonitorOff />}>Өвчтөн алга. Mock мониторыг ажиллуулна уу.</Empty>
        ) : ps.length ? (
          ps.map((p) => <BedRow key={p.pid} p={p} />)
        ) : (
          <Empty icon={tab === "icu" ? <MonitorOff /> : <ClipboardX />}>
            {tab === "icu" ? "ЭМТ-д" : "Тасагт"} өвчтөн алга.{simStatus?.enabled && !cloud ? " «Хүлээн авах» товчоор өвчтөн нэмнэ үү." : ""}
          </Empty>
        )}
      </div>
    </Card>
  );
}

export function Empty({ icon, children, className }: { icon?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("px-4 py-7 text-center text-mut [&>svg.lucide]:mx-auto [&>svg.lucide]:mb-2 [&>svg.lucide]:block [&>svg.lucide]:size-7 [&>svg.lucide]:opacity-60", className)}>
      {icon}
      {children}
    </div>
  );
}
