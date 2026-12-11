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
    <header className="sticky top-0 z-10 flex flex-wrap items-center gap-x-[22px] gap-y-2 bg-top px-[18px] py-2.5 text-[#e8ebee]">
      <span className="flex items-center gap-2.5 font-display text-[17px] font-bold tracking-[.2px]">
        <HeartPulse className="!size-[22px] text-[#ff5c50]" />SepSight
      </span>
      <span className="text-xs text-[#9aa4ae]">
        {cloud ? <>Үүлэн харагдац <span className="rounded-md border border-[#39424b] px-2 py-[3px] text-xs text-[#c3cad3]">зөвхөн унших</span></> : "Сепсисийн эрт сэрэмжлүүлэг · сувилагчийн самбар"}
      </span>
      <span className="flex-1" />
      <span className="inline-flex items-center gap-1.5 text-xs text-[#9aa4ae]" role="status">
        <span className={cn("size-2 rounded-full bg-[#6b7580]", conn && "bg-[#4cc38a] shadow-[0_0_0_3px_#4cc38a33]")} />
        {conn == null ? "холбогдож байна" : conn ? (cloud ? "үүлтэй шууд холбогдсон" : "шууд холбогдсон") : "холболт тасарсан, дахин оролдож байна"}
      </span>
      <span className="grid text-right leading-[1.1]">
        <span className="text-xs text-[#9aa4ae]">Симуляцийн цаг</span>
        <b className="num text-xl">{fmt(S.clock)}</b>
      </span>
      {!cloud && <Button variant="top" onClick={onHand}><ClipboardList />Ээлж хүлээлцэх</Button>}
      {!cloud && <Button variant="topPrimary" onClick={onEntry}><ClipboardPlus />Хэмжилт оруулах</Button>}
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
        onEntry={() => (S.patients.length ? setEntry(true) : toast("Эхлээд өвчтөн бүртгэгдсэн байх хэрэгтэй"))}
      />
      <div className="mx-auto grid max-w-[1680px] grid-cols-[minmax(0,340px)_minmax(0,1fr)_minmax(0,300px)] items-start gap-3.5 p-3.5 max-[1180px]:grid-cols-[minmax(0,320px)_minmax(0,1fr)] max-[760px]:grid-cols-[minmax(0,1fr)]">
        <BedBoard onAdmit={() => setAdmit(true)} error={error} />
        {error ? <main /> : <PatientDetail />}
        <AlertsFeed />
      </div>
      <footer className="px-[18px] pb-6 pt-1.5 text-center text-xs text-mut">
        Шийдвэр гаргахад туслах хэрэгсэл: онош тавихгүй, эмчилгээ зааж өгөхгүй. Өгөгдөл: PhysioNet/CinC 2019, B эмнэлэг (сургалтад ороогүй), CC BY 4.0. Загвар: LightGBM ×2, Cap48 · Icon: Lucide (ISC).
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
