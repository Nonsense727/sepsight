// GenAI (RAG) explanation box: cached explanation of the latest alert, or one generated on request.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ClipboardList, FileText, Loader, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { fmt } from "@/lib/format";
import type { Explanation as Ex, Score } from "@/lib/types";
import { useDash } from "@/state";

type Gx = (Ex & { loading?: false; auto?: boolean }) | { loading: true };
// generated explanations live for the whole session, per patient (like the old GX map)
const manual: Record<string, Gx> = {};

const box = "rounded-lg bg-sf2 px-3.5 py-3 ring-1 ring-line ring-inset";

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
    <Button size="sm" disabled={!s} onClick={run}>
      <Sparkles />
      {cloud ? "Edge дээр гаргасан тайлбар" : g && !g.loading ? "Дахин тайлбарлах" : "GenAI тайлбар гаргах"}
    </Button>
  );
  if (!g)
    return <div className={box}><div className="flex flex-wrap items-center gap-2.5">{btn}<span className="src">NEWS2 · Sepsis-3 эх сурвалжтай</span></div></div>;
  if (g.loading)
    return <div className={box}><span className="src inline-flex items-center gap-1.5"><Loader className="animate-spin" />Бэлдэж байна…</span></div>;
  if (g.error) return <div className={box}><div className="flex flex-wrap items-center gap-2">{btn}<span className="text-[13px] text-bad">{g.error}</span></div></div>;
  const llm = g.source !== "template";
  const when = g.hour === s?.hour ? "сүүлийн цаг" : firstTs && g.hour != null ? fmt(new Date(new Date(firstTs).getTime() + g.hour * 3600e3)) : "өмнөх цаг";
  return (
    <div className={box}>
      <div className="mb-1.5 flex flex-wrap items-center gap-1.5 text-[13px] font-semibold [&_svg.lucide]:size-3.5 [&_svg.lucide]:text-mut">
        {llm ? <Sparkles /> : <FileText />}
        {llm ? "GenAI" : "Загвар текст"}
        <span className="font-normal text-mut">· {when}</span>
      </div>
      <div className="text-[13px] leading-relaxed">{g.summary}</div>
      {!!g.evidence?.length && (
        <ul className="my-2 grid list-none gap-1 p-0 text-[13px]">
          {g.evidence.map((e, i) => <li key={i}><span className="font-semibold">{e.feature}</span> <span className="text-mut">—</span> {e.observation}</li>)}
        </ul>
      )}
      {g.monitoring && (
        <div className="my-2 flex items-start gap-2 rounded-md border-l-[3px] border-warn bg-sf px-2.5 py-1.5 text-[13px] [&_svg.lucide]:mt-0.5 [&_svg.lucide]:size-3.5">
          <ClipboardList />
          <div><b className="font-semibold">Хяналт:</b> {g.monitoring}</div>
        </div>
      )}
      <div className="src mt-2">{(g.citations || []).map((c) => c.title).join(" · ")}</div>
      <div className="src">
        {llm ? `${g.source} · шалгасан` : (g.problems || []).join("; ")} · {g.latency_ms} мс{g.cached ? " · хадгалснаас" : ""}
      </div>
      <div className="mt-2.5">{btn}</div>
    </div>
  );
}
