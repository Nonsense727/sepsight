// Shift handover report (ISBAR, GenAI #2): the card in the patient detail and the report body.
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardList, FilePlus, Loader } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { isbar } from "@/lib/api";
import type { Isbar } from "@/lib/types";
import { useDash } from "@/state";

export const ISBAR_ROWS: [keyof Isbar, string, string][] = [
  ["identify", "I", "Таних"],
  ["situation", "S", "Одоогийн байдал"],
  ["background", "B", "Ээлжинд болсон"],
  ["assessment", "A", "Үнэлгээ"],
  ["recommendation", "R", "Хийх ажил (эмнэлгийн NEWS хүснэгт)"],
];

export const isbarSource = (r: Isbar) => {
  const llm = !!r.source && r.source !== "template";
  return `${r.shift || ""} · ${llm ? r.source + " · кодын шалгалт давсан" : "загвар текст (LLM ашиглагдаагүй)"}${r.problems?.length && !llm ? " · " + r.problems.join("; ") : ""}`;
};

export function IsbarBody({ r }: { r: Isbar }) {
  return (
    <>
      <dl className="mt-2 grid grid-cols-[30px_minmax(0,1fr)] gap-x-2.5 gap-y-2">
        {ISBAR_ROWS.map(([k, l, name]) => (
          <div key={k} className="contents">
            <dt className="grid size-[26px] place-items-center rounded-md bg-accbg font-display text-[13px] font-bold text-acc">{l}</dt>
            <dd className="m-0 pt-[3px] leading-normal">
              <small className="block text-[11px] uppercase tracking-[.3px] text-mut">{name}</small>
              {String(r[k] ?? "")}
            </dd>
          </div>
        ))}
      </dl>
      <div className="src mt-1.5">{isbarSource(r)}</div>
    </>
  );
}

export function IsbarCard({ pid }: { pid: string }) {
  const { S } = useDash();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const q = useQuery({ queryKey: ["isbar", pid], queryFn: () => isbar.get(pid) });
  const r = q.data;
  async function make() {
    setBusy(true);
    const out = await isbar.make(pid).catch(() => null);
    if (out) qc.setQueryData(["isbar", pid], out);
    else toast("Тайлан гаргаж чадсангүй");
    setBusy(false);
  }
  return (
    <>
      <div className="mb-2 flex flex-wrap items-center gap-2.5">
        <h3 className="m-0 flex items-center gap-1.5 font-display text-base font-semibold"><ClipboardList />Ээлжийн тайлан (ISBAR)</h3>
        <span className="ml-auto">
          <Button size="sm" disabled={busy} onClick={make}>
            {busy ? <><Loader className="animate-spin" />Бэлдэж байна…</> : <><FilePlus />{r ? "Шинэчлэх" : "ISBAR гаргах"}</>}
          </Button>
        </span>
      </div>
      {r ? <IsbarBody r={r} /> : (
        <div className="src">Тайлан алга. {S.isbar_auto === false ? "Товч дарж гаргана уу." : "08:00 ба 20:00-д автоматаар гарна, эсвэл одоо гаргана уу."}</div>
      )}
    </>
  );
}
