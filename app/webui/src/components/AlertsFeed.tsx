// Right panel "Нээлттэй дохио" (open alerts) and the alert row shared with the patient history.
import { useQuery } from "@tanstack/react-query";
import { Activity, Bell, BellOff, BellRing, Check, ClockAlert, Gauge } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { fmt } from "@/lib/format";
import type { Alert } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useDash } from "@/state";
import { Empty } from "./BedBoard";

const KIND: Record<string, [string, typeof Activity, string]> = {
  ml: ["ML эрсдэл", Activity, "bg-badbg text-bad"],
  news2: ["NEWS2", Gauge, "bg-warnbg text-warn"],
  overdue: ["Хоцорсон хэмжилт", ClockAlert, "bg-accbg text-acc"],
};

export function AlertItem({ a, meta, children }: { a: Alert; meta?: React.ReactNode; children?: React.ReactNode }) {
  const [name, Icon, tone] = KIND[a.kind] || [a.kind, Bell, "bg-sf2 text-mut"];
  return (
    <div className="grid grid-cols-[24px_minmax(0,1fr)] gap-x-2.5 border-b border-line px-4 py-3 last:border-b-0">
      <span className={cn("mt-px grid size-6 place-items-center rounded-md [&_svg.lucide]:size-3.5", tone)}><Icon /></span>
      <div className="grid gap-0.5">
        <div className="flex items-baseline gap-2">
          <span className="text-[13px] font-semibold">{name}</span>
          <span className="ml-auto shrink-0 text-[11px] tabular-nums text-mut">{fmt(a.ts)}</span>
        </div>
        <div className="text-[13px] leading-snug text-ink/85">{a.message}</div>
        {(meta || children) && <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-mut">{meta}{children}</div>}
      </div>
    </div>
  );
}

export function AlertsFeed() {
  const { api, cloud, S, select, soon } = useDash();
  const q = useQuery({ queryKey: ["alerts"], queryFn: () => api.alerts() });
  const bed = Object.fromEntries(S.patients.map((p) => [p.pid, p.bed]));
  // cloud: only patients still on the board (the gateway filters this itself)
  const al = (q.data ?? []).filter((a) => !cloud || a.pid in bed);
  return (
    <Card className="self-start max-[1180px]:col-start-1 max-[760px]:col-auto">
      <CardHeader>
        <BellRing className="text-mut" />
        <CardTitle>Нээлттэй дохио</CardTitle>
        <span className={cn("ml-auto rounded-full px-2 py-0.5 text-xs font-semibold tabular-nums", al.length ? "bg-badbg text-bad" : "bg-sf2 text-mut")}>{al.length}</span>
      </CardHeader>
      <div className="max-h-[calc(100vh-150px)] overflow-auto">
        {al.length ? al.map((a) => (
          <AlertItem
            key={a.id}
            a={a}
            meta={
              <a
                href="#"
                className="rounded-md bg-sf2 px-1.5 py-0.5 font-semibold text-acc no-underline ring-1 ring-line ring-inset hover:bg-accbg"
                onClick={(e) => { e.preventDefault(); select(a.pid); }}
              >
                {bed[a.pid] || a.pid}
              </a>
            }
          >
            {!cloud && (
              <Button size="sm" variant="ghost" className="ml-auto min-h-7 px-2 text-mut hover:text-ink" onClick={async () => { await api.ack(a.id); soon(); }}>
                <Check />Танилцсан
              </Button>
            )}
          </AlertItem>
        )) : (
          <Empty icon={<BellOff />}>Дохио алга</Empty>
        )}
      </div>
    </Card>
  );
}
