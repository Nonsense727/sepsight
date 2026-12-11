// Explanation panel: the template sentence from the SHAP drivers, and the GenAI (RAG) explanation box.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ClipboardList, FileText, Loader, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { fmt, label, LVL, PARTS, pct } from "@/lib/format";
import type { Explanation as Ex, Score } from "@/lib/types";
import { useDash } from "@/state";

export function TemplateText({ s, thr }: { s: Score | undefined; thr: number }) {
  if (!s) return <>Оноо хараахан тооцогдоогүй.</>;
  const up = s.drivers.filter((d) => d.shap > 0).slice(0, 3).map((d) => label(d.feature));
  const dn = s.drivers.filter((d) => d.shap < 0).slice(0, 2).map((d) => label(d.feature));
  return (
    <>
      Сепсисийн эрсдэл <b className="font-semibold">{pct(s.risk)}</b> (босго {pct(thr)}), NEWS2 <b className="font-semibold">{s.news2}</b> · {LVL[s.level][0].toLowerCase()} түвшин.{" "}
      {up.length > 0 && <>Эрсдэлийг өсгөж буй: {up.join(", ")}. </>}
      {dn.length > 0 && <>Бууруулж буй: {dn.join(", ")}. </>}
      {!!s.news?.missing?.length && <span className="src">NEWS2-т дутуу: {s.news.missing.map((m) => PARTS[m] || m).join(", ")}.</span>}
    </>
  );
}

type Gx = (Ex & { loading?: false; auto?: boolean }) | { loading: true };
// generated explanations live for the whole session, per patient (like the old GX map)
const manual: Record<string, Gx> = {};

const box = "mt-3 rounded-[10px] border border-line bg-sf2 px-3.5 py-3";

export function GenAiBox({ pid, s, firstTs }: { pid: string; s: Score | undefined; firstTs: string | undefined }) {
  const { api, cloud } = useDash();
  const [, bump] = useState(0);
  const mine = manual[pid];
  // newest cached explanation (made for the latest alert), re-read on every live update until one is generated here
  const cached = useQuery({
    queryKey: ["explain-cached", pid],
    queryFn: () => api.cachedExplain(pid).catch(() => null),
    enabled: !mine,
  });
  const g: Gx | undefined = mine ?? (cached.data && !cached.data.error ? { ...cached.data, auto: true } : undefined);

  async function run() {
    manual[pid] = { loading: true };
    bump((n) => n + 1);
    try {
      manual[pid] = await api.explain(pid);
    } catch {
      manual[pid] = { error: "Сервертэй холбогдож чадсангүй" };
    }
    bump((n) => n + 1);
  }

  const btn = (
    <Button disabled={!s} onClick={run}>
      <Sparkles />
      {cloud ? "Edge дээр гаргасан тайлбар" : g && !g.loading ? "Дахин тайлбарлах" : "GenAI тайлбар гаргах"}
    </Button>
  );
  if (!g)
    return (
      <div className={box}>
        <div className="flex flex-wrap items-center gap-2.5">{btn}<span className="src">NEWS2, Sepsis-3, шинжийн толь дээр тулгуурласан RAG тайлбар</span></div>
      </div>
    );
  if (g.loading)
    return <div className={box}><span className="src inline-flex items-center gap-1.5"><Loader className="animate-spin" />Тайлбар бэлдэж байна…</span></div>;
  if (g.error) return <div className={box}><div className="flex flex-wrap items-center gap-2">{btn}<span className="text-bad">{g.error}</span></div></div>;
  const llm = g.source !== "template";
  const when = g.hour === s?.hour ? "сүүлийн цагийн" : firstTs && g.hour != null ? fmt(new Date(new Date(firstTs).getTime() + g.hour * 3600e3)) : "өмнөх цагийн";
  return (
    <div className={box}>
      <h3 className="m-0 mb-1.5 flex flex-wrap items-center gap-1.5 text-[13px] font-semibold">
        {llm ? <Sparkles /> : <FileText />}
        {llm ? "GenAI тайлбар" : "Загвар текст (LLM ашиглагдаагүй)"} <span className="src font-normal">· {when} үнэлгээ (дохио гарсан цаг)</span>
      </h3>
      <div>{g.summary}</div>
      {!!g.evidence?.length && (
        <ul className="my-1.5 list-disc pl-[18px]">{g.evidence.map((e, i) => <li key={i}><b className="font-semibold">{e.feature}:</b> {e.observation}</li>)}</ul>
      )}
      {g.monitoring && (
        <div className="my-2 flex items-start gap-2 border-l-[3px] border-warn bg-sf px-2.5 py-1.5">
          <ClipboardList className="mt-0.5" />
          <div><b className="font-semibold">Хяналт (эмнэлгийн NEWS хүснэгт):</b> {g.monitoring}</div>
        </div>
      )}
      <div className="src">Эх сурвалж: {(g.citations || []).map((c) => c.title).join(" · ")}</div>
      <div className="src">
        {llm ? `${g.source} · кодын шалгалт давсан` : (g.problems || []).join("; ")} · {g.latency_ms} мс{g.cached ? " · хадгалснаас" : ""}
      </div>
      <div className="mt-2">{btn}</div>
    </div>
  );
}
