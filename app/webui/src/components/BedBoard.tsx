// Left panel "Орнууд": ICU / ward segmented tabs, status summary and the bed rows (worst first).
import { BedDouble, ClipboardPen, Clock, ClockAlert, Monitor, TriangleAlert, UserPlus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { css } from "@/lib/css";
import { t } from "@/lib/i18n";
import { hm, LVL, pct, riskCls, sexTxt, sortBeds, status, toneText, unitOf } from "@/lib/format";
import type { PatientRow, Unit } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useDash } from "@/state";
import { RiskSpark } from "./Sparkline";
import { STATUS, StatusPill } from "./Status";

function Due({ p, clock }: { p: PatientRow; clock: string | null }) {
  if (p.mode !== "ward") return <span className="inline-flex items-center gap-1"><Monitor />{t("монитор")}</span>;
  if (!p.next_due || !clock) return null;
  const late = (new Date(clock).getTime() - new Date(p.next_due).getTime()) / 60000;
  return late > 0
    ? <span className="inline-flex items-center gap-1 font-semibold text-bad"><ClockAlert />{t("{n} мин хоцорсон", { n: Math.round(late) })}</span>
    : <span className="inline-flex items-center gap-1"><Clock />{hm(new Date(p.next_due))}</span>;
}

function BedRow({ p }: { p: PatientRow }) {
  const { S, sel, select } = useDash();
  const s = p.score;
  const st = status(p, S.threshold);
  const rc = riskCls(s?.risk, S.threshold);
  const tone = s ? LVL[s.level][1] : "none";
  const on = p.pid === sel;
  const StIcon = STATUS[st].Icon;
  return (
    <button
      type="button"
      data-pid={p.pid}
      aria-pressed={on}
      aria-label={`${p.bed} ${p.pid} · ${t(STATUS[st].text)}`}
      // select on pointerdown: a live refresh between press and release must not swallow the click
      onPointerDown={(e) => e.button === 0 && select(p.pid)}
      onClick={() => select(p.pid)}
      className={cn(
        "relative grid w-full cursor-pointer grid-cols-[40px_minmax(0,1fr)_72px_58px] items-center gap-x-2.5 overflow-hidden rounded-lg border border-transparent py-2.5 pl-3.5 pr-2.5 text-left transition-colors hover:bg-sf2",
        on && "border-acc/60 bg-accbg hover:bg-accbg",
      )}
    >
      {st !== "ok" && <span className={cn("absolute inset-y-2 left-0 w-[3px] rounded-r", STATUS[st].bar)} aria-hidden="true" />}
      <span className="num text-[22px] leading-none tracking-tight">
        {(p.bed || "").replace(/\D/g, "") || "—"}
        <small className="mt-1 block font-sans text-[10px] font-semibold tracking-[.06em] text-mut">{p.mode === "ward" ? t("ТАСАГ") : t("ЭМТ")}</small>
      </span>
      <span className="grid gap-0.5">
        <span className="truncate text-[13px] font-semibold">{p.pid}</span>
        <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-mut [&_svg.lucide]:size-3.5">
          {p.age != null && <span>{t("{n} нас", { n: Math.round(p.age) })}{p.gender != null ? " · " + sexTxt(p.gender) : ""}</span>}
          <Due p={p} clock={S.clock} />
          {p.open_alerts > 0 && <span className="inline-flex items-center gap-0.5 font-semibold text-bad"><TriangleAlert />{p.open_alerts}</span>}
        </span>
      </span>
      <RiskSpark vals={p.risk_hist || []} w={72} h={28} color={css(rc === "bad" ? "--bad" : rc === "warn" ? "--warn" : "--acc")} thr={S.threshold} />
      <span className="grid justify-items-end gap-1">
        <span className={cn("num inline-flex items-center gap-1 text-[18px] leading-none", toneText[rc])}>
          {st !== "ok" && <StIcon className="!size-3.5" />}{pct(s?.risk)}
        </span>
        <span className={cn("text-[11px] font-semibold", toneText[tone])}>NEWS {s ? s.news2 : "–"}</span>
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
    return (
      <span className="inline-flex items-center gap-1 text-xs tabular-nums text-mut">
        {xs.length}
        {b > 0 && <span className="inline-flex items-center gap-0.5 rounded-full bg-badbg px-1.5 font-semibold text-bad"><TriangleAlert className="!size-3" />{b}</span>}
      </span>
    );
  };
  return (
    <Card className="self-start">
      <CardHeader>
        <BedDouble className="text-mut" />
        <CardTitle>{t("Орнууд")}</CardTitle>
        <span className="text-xs tabular-nums text-mut">{all.length || ""}</span>
        {simStatus?.enabled && !cloud && (
          <Button size="sm" className="ml-auto" onClick={onAdmit}><UserPlus />{t("Хүлээн авах")}</Button>
        )}
      </CardHeader>
      <div className="grid gap-2.5 p-3">
        <Tabs value={tab} onValueChange={(v) => chooseTab(v as Unit)}>
          <TabsList>
            <TabsTrigger value="icu"><Monitor />{t("ЭМТ")}{count("icu")}</TabsTrigger>
            <TabsTrigger value="ward"><ClipboardPen />{t("Тасаг")}{count("ward")}</TabsTrigger>
          </TabsList>
        </Tabs>
        {ps.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {(["bad", "warn", "ok"] as const).map((k) => <StatusPill key={k} st={k} n={n[k]} className={n[k] ? "" : "opacity-55"} />)}
          </div>
        )}
      </div>
      <div className="grid gap-0.5 px-1.5 pb-1.5">
        {error ? (
          <Empty>{t("Үүлтэй холбогдсонгүй")}: {error}</Empty>
        ) : !loaded ? (
          <Empty>{t("Ачаалж байна…")}</Empty>
        ) : ps.length ? (
          ps.map((p) => <BedRow key={p.pid} p={p} />)
        ) : (
          <Empty>{tab === "icu" ? t("ЭМТ-д өвчтөн алга") : t("Тасагт өвчтөн алга")}</Empty>
        )}
      </div>
    </Card>
  );
}

export function Empty({ icon, children, className }: { icon?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("px-4 py-8 text-center text-[13px] text-mut [&>svg.lucide]:mx-auto [&>svg.lucide]:mb-2 [&>svg.lucide]:block [&>svg.lucide]:size-6 [&>svg.lucide]:opacity-50", className)}>
      {icon}
      {children}
    </div>
  );
}
