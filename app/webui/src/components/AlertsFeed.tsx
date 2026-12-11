// Right panel "Нээлттэй дохио" (open alerts) and the alert row shared with the patient history.
import { useQuery } from "@tanstack/react-query";
import { Activity, Bell, BellOff, BellRing, Check, ClockAlert, Gauge } from "lucide-react";
import { Badge } from "@/components/ui/badge";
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

export function AlertItem({ a, children }: { a: Alert; children?: React.ReactNode }) {
  const [name, Icon, tone] = KIND[a.kind] || [a.kind, Bell, "bg-sf2 text-mut"];
  return (
    <div className="grid grid-cols-[22px_minmax(0,1fr)] gap-2 border-b border-line px-3.5 py-2.5">
      <span className={cn("grid size-[22px] place-items-center rounded-md [&_svg.lucide]:size-3.5", tone)}><Icon /></span>
      <div>
        <div className="text-[13px] font-semibold">{name}</div>
        <div className="text-[13px]">{a.message}</div>
        {children}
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
        <BellRing />
        <CardTitle>Нээлттэй дохио</CardTitle>
        <Badge variant={al.length ? "bad" : "none"}>{al.length}</Badge>
      </CardHeader>
      <div className="max-h-[calc(100vh-170px)] overflow-auto">
        {al.length ? al.map((a) => (
          <AlertItem key={a.id} a={a}>
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-mut">
              <a href="#" className="font-semibold text-acc no-underline" onClick={(e) => { e.preventDefault(); select(a.pid); }}>
                {bed[a.pid] || a.pid}
              </a>
              <span>{fmt(a.ts)}</span>
            </div>
            {!cloud && (
              <Button size="sm" className="mt-1.5" onClick={async () => { await api.ack(a.id); soon(); }}>
                <Check />Танилцсан
              </Button>
            )}
          </AlertItem>
        )) : (
          <Empty icon={<BellOff />}>{q.data ? "Нээлттэй дохио алга" : "Дохио алга"}</Empty>
        )}
      </div>
    </Card>
  );
}
