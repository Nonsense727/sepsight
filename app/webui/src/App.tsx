import { useEffect, useState } from "react";
import { ClipboardList, ClipboardPlus, HeartPulse } from "lucide-react";
import { toast } from "sonner";
import { AdmitDialog } from "@/components/AdmitDialog";
import { AlertsFeed } from "@/components/AlertsFeed";
import { BedBoard } from "@/components/BedBoard";
import { EntryDialog } from "@/components/EntryDialog";
import { HandoverDialog } from "@/components/HandoverDialog";
import { PatientDetail } from "@/components/PatientDetail";
import { Button } from "@/components/ui/button";
import { Toaster } from "@/components/ui/sonner";
import { CLOUD, initCloud, LOCAL, type Api } from "@/lib/api";
import { fmt } from "@/lib/format";
import { cn } from "@/lib/utils";
import { DashProvider, useDash } from "@/state";

function TopBar({ onEntry, onHand }: { onEntry: () => void; onHand: () => void }) {
  const { S, conn, cloud } = useDash();
  return (
    <header className="sticky top-0 z-10 border-b border-line bg-sf/85 backdrop-blur-md">
      <div className="mx-auto flex max-w-[1680px] flex-wrap items-center gap-x-5 gap-y-2 px-4 py-2.5">
        <span className="flex items-center gap-2 font-display text-[17px] font-bold tracking-tight">
          <span className="grid size-7 place-items-center rounded-lg bg-badbg text-bad"><HeartPulse className="!size-4" /></span>
          SepSight
        </span>
        <span className="text-[13px] text-mut max-[560px]:hidden">
          {cloud ? <span className="inline-flex items-center gap-2">Үүлэн харагдац <span className="rounded-md px-1.5 py-0.5 text-[11px] font-semibold ring-1 ring-line ring-inset">зөвхөн унших</span></span> : "Сувилагчийн самбар"}
        </span>
        <span className="flex-1" />
        <span className="inline-flex items-center gap-1.5 text-xs text-mut" role="status">
          <span className={cn("size-2 rounded-full bg-mut/60", conn && "bg-ok ring-3 ring-ok/25")} />
          {conn == null ? "холбогдож байна" : conn ? (cloud ? "үүл · шууд" : "шууд") : "холболт тасарсан"}
        </span>
        <span className="grid text-right leading-tight">
          <span className="cap">Симуляцийн цаг</span>
          <b className="num text-lg">{fmt(S.clock)}</b>
        </span>
        {!cloud && <Button size="sm" className="min-h-9" onClick={onHand}><ClipboardList />Ээлж хүлээлцэх</Button>}
        {!cloud && <Button size="sm" variant="default" className="min-h-9" onClick={onEntry}><ClipboardPlus />Хэмжилт оруулах</Button>}
      </div>
    </header>
  );
}

function Dashboard({ error }: { error?: string | null }) {
  const { S, cloud } = useDash();
  const [entry, setEntry] = useState(false);
  const [admit, setAdmit] = useState(false);
  const [hand, setHand] = useState(false);
  return (
    <>
      <TopBar
        onHand={() => setHand(true)}
        onEntry={() => (S.patients.length ? setEntry(true) : toast("Өвчтөн алга"))}
      />
      {/* left: ward (beds, open alerts) · middle: this patient's numbers and trends · right: this patient's alerts, notes, explanation */}
      <div className="mx-auto grid max-w-[1680px] grid-cols-[minmax(0,320px)_minmax(0,1fr)_minmax(0,380px)] items-start gap-4 p-4 max-[1180px]:grid-cols-[minmax(0,320px)_minmax(0,1fr)] max-[760px]:grid-cols-[minmax(0,1fr)]">
        <div className="grid gap-4 max-[1180px]:row-span-2 max-[760px]:row-span-1">
          <BedBoard onAdmit={() => setAdmit(true)} error={error} />
          <AlertsFeed />
        </div>
        {error ? <main /> : <PatientDetail />}
      </div>
      <footer className="px-4 pb-6 pt-2 text-center text-[11px] text-mut">
        Шийдвэр дэмжих хэрэгсэл, онош биш · Өгөгдөл: PhysioNet/CinC 2019 (CC BY 4.0)
      </footer>
      {!cloud && <EntryDialog open={entry} onOpenChange={setEntry} />}
      {!cloud && <AdmitDialog open={admit} onOpenChange={setAdmit} />}
      {!cloud && <HandoverDialog open={hand} onOpenChange={setHand} />}
      <Toaster />
    </>
  );
}

// Cloud mode stays on screen when Supabase can't be reached: the bed panel shows why.
const OFFLINE: Api = {
  ...LOCAL,
  patients: async () => ({ clock: null, threshold: 0.1, patients: [] }),
  alerts: async () => [],
  subscribe: () => () => undefined,
};

/** Repaint canvas / SVG colours when the system switches between light and dark. */
function useSchemeKey() {
  const [k, setK] = useState(0);
  useEffect(() => {
    const m = matchMedia("(prefers-color-scheme: dark)");
    const on = () => setK((n) => n + 1);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return k;
}

export default function App() {
  const [api, setApi] = useState<Api | null>(CLOUD ? null : LOCAL);
  const [error, setError] = useState<string | null>(null);
  const scheme = useSchemeKey();
  useEffect(() => {
    if (!CLOUD) return;
    document.title = "SepSight · Үүлэн харагдац";
    initCloud().then(setApi, (e) => {
      setError(String(e?.message || e));
      setApi(OFFLINE);
    });
  }, []);
  if (!api) return null;
  return (
    <DashProvider api={api} cloud={CLOUD}>
      <Dashboard key={scheme} error={error} />
    </DashProvider>
  );
}
