import { type ReactNode, useEffect, useState } from "react";
import { ClipboardList, ClipboardPlus, HeartPulse, Moon, Sun } from "lucide-react";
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
import { applyPrefs, lang, setLang, setTheme, t, theme } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { DashProvider, useDash } from "@/state";

/** Two-option pill switch (Өдөр | Шөнө, MGL | ENG). */
function Seg<T extends string>({ value, opts, onPick, label }: { value: T; opts: [T, ReactNode, string][]; onPick: (v: T) => void; label: string }) {
  return (
    <span role="radiogroup" aria-label={label} className="inline-flex rounded-lg p-0.5 ring-1 ring-line ring-inset">
      {opts.map(([v, body, title]) => (
        <button
          key={v}
          role="radio"
          aria-checked={value === v}
          title={title}
          onClick={() => value !== v && onPick(v)}
          className={cn("inline-flex min-h-7 items-center gap-1 rounded-md px-2 text-[11px] font-semibold text-mut transition-colors", value === v && "bg-sf2 text-ink shadow-sm")}
        >
          {body}
        </button>
      ))}
    </span>
  );
}

function Prefs({ onChange }: { onChange: () => void }) {
  return (
    <span className="flex items-center gap-1.5">
      <Seg
        label={t("Өдөр") + " / " + t("Шөнө")}
        value={theme}
        onPick={(v) => { setTheme(v); onChange(); }}
        opts={[["light", <Sun className="!size-3.5" />, t("Өдөр")], ["dark", <Moon className="!size-3.5" />, t("Шөнө")]]}
      />
      <Seg
        label={t("Хэл")}
        value={lang}
        onPick={(v) => { setLang(v); onChange(); }}
        opts={[["mn", "MGL", "Монгол"], ["en", "ENG", "English"]]}
      />
    </span>
  );
}

function TopBar({ onEntry, onHand, onPrefs }: { onEntry: () => void; onHand: () => void; onPrefs: () => void }) {
  const { S, conn, cloud } = useDash();
  return (
    <header className="sticky top-0 z-10 border-b border-line bg-sf/85 backdrop-blur-md">
      <div className="mx-auto flex max-w-[1680px] flex-wrap items-center gap-x-5 gap-y-2 px-4 py-2.5">
        <span className="flex items-center gap-2 font-display text-[17px] font-bold tracking-tight">
          <span className="grid size-7 place-items-center rounded-lg bg-badbg text-bad"><HeartPulse className="!size-4" /></span>
          SepSight
        </span>
        {cloud && <span className="rounded-md px-1.5 py-0.5 text-[11px] font-semibold text-mut ring-1 ring-line ring-inset max-[560px]:hidden">{t("зөвхөн унших")}</span>}
        <span className="flex-1" />
        {/* only a broken connection gets words; a live one is just the green dot */}
        <span className="inline-flex items-center gap-1.5 text-xs text-bad" role="status" title={conn ? t("Шууд холбогдсон") : undefined}>
          <span className={cn("size-2 rounded-full bg-mut/60", conn && "bg-ok ring-3 ring-ok/25", conn === false && "bg-bad")} />
          {conn === false && t("холболт тасарсан")}
        </span>
        <b className="num text-lg">{fmt(S.clock)}</b>
        <Prefs onChange={onPrefs} />
        {!cloud && <Button size="sm" className="min-h-9" onClick={onHand}><ClipboardList />{t("Ээлж хүлээлцэх")}</Button>}
        {!cloud && <Button size="sm" variant="default" className="min-h-9" onClick={onEntry}><ClipboardPlus />{t("Хэмжилт оруулах")}</Button>}
      </div>
    </header>
  );
}

function Dashboard({ error, onPrefs }: { error?: string | null; onPrefs: () => void }) {
  const { S, cloud } = useDash();
  const [entry, setEntry] = useState(false);
  const [admit, setAdmit] = useState(false);
  const [hand, setHand] = useState(false);
  return (
    <>
      <TopBar
        onHand={() => setHand(true)}
        onPrefs={onPrefs}
        onEntry={() => (S.patients.length ? setEntry(true) : toast(t("Өвчтөн алга")))}
      />
      {/* left: ward (beds, open alerts) · middle: this patient's numbers and trends · right: this patient's alerts, notes, explanation */}
      <div className="mx-auto grid max-w-[1680px] grid-cols-[minmax(0,320px)_minmax(0,1fr)_minmax(0,380px)] items-start gap-4 p-4 max-[1180px]:grid-cols-[minmax(0,320px)_minmax(0,1fr)] max-[760px]:grid-cols-[minmax(0,1fr)]">
        <div className="grid gap-4 max-[1180px]:row-span-2 max-[760px]:row-span-1">
          <BedBoard onAdmit={() => setAdmit(true)} error={error} />
          <AlertsFeed />
        </div>
        {error ? <main /> : <PatientDetail />}
      </div>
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

applyPrefs();

export default function App() {
  const [api, setApi] = useState<Api | null>(CLOUD ? null : LOCAL);
  const [error, setError] = useState<string | null>(null);
  // a theme or language change remounts the dashboard: canvas colours and all text are read again
  const [ver, setVer] = useState(0);
  useEffect(() => {
    if (!CLOUD) return;
    document.title = "SepSight";
    initCloud().then(setApi, (e) => {
      setError(String(e?.message || e));
      setApi(OFFLINE);
    });
  }, []);
  if (!api) return null;
  return (
    <DashProvider api={api} cloud={CLOUD}>
      <Dashboard key={ver} error={error} onPrefs={() => setVer((n) => n + 1)} />
    </DashProvider>
  );
}
