// Dashboard state: data (TanStack Query, refreshed by the live event stream), the selected bed,
// the bed-board tab and the record replay. One provider, read with useDash().
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { sim, type Api } from "@/lib/api";
import { unitOf } from "@/lib/format";
import type { PatientsResp, SimStatus, Unit } from "@/lib/types";

export interface Replay {
  pid: string;
  h: number;
  playing: boolean;
  speed: number; // hours per second
}

interface Dash {
  api: Api;
  cloud: boolean;
  S: PatientsResp;
  loaded: boolean;
  simStatus: SimStatus | null;
  sel: string | null;
  tab: Unit;
  /** Detail shows "no patient in this tab" instead of the first-run hint. */
  tabEmpty: boolean;
  select(pid: string): void;
  chooseTab(t: Unit): void;
  deselect(): void;
  setPending(pid: string): void;
  /** Re-read everything now; resolves when the bed list is fresh. */
  refresh(): Promise<void>;
  /** Re-read in 300 ms (several events in a row make one refresh). */
  soon(delay?: number): void;
  rp: Replay | null;
  setRp: React.Dispatch<React.SetStateAction<Replay | null>>;
  conn: boolean | null;
}

const Ctx = createContext<Dash | null>(null);
export const useDash = () => {
  const d = useContext(Ctx);
  if (!d) throw new Error("useDash outside provider");
  return d;
};

const EMPTY: PatientsResp = { clock: null, threshold: 0.1, patients: [] };
// the catalogue and handover sheet are read on demand, not on every live event
const LIVE = (k: unknown) => k !== "catalog" && k !== "handover" && k !== "sim";

export function DashProvider({ api, cloud, children }: { api: Api; cloud: boolean; children: ReactNode }) {
  const qc = useQueryClient();
  const patients = useQuery({ queryKey: ["patients"], queryFn: () => api.patients() });
  const simQ = useQuery({ queryKey: ["sim"], queryFn: () => sim.status().catch(() => null), enabled: !cloud });
  const S = patients.data ?? EMPTY;

  const [sel, setSel] = useState<string | null>(null);
  const [tab, setTab] = useState<Unit>("icu");
  const [tabChosen, setTabChosen] = useState(false);
  const [tabEmpty, setTabEmpty] = useState(false);
  const [rp, setRp] = useState<Replay | null>(null);
  const [conn, setConn] = useState<boolean | null>(null);
  const pend = useRef<string | null>(null);

  const refresh = useCallback(async () => {
    await qc.invalidateQueries({ predicate: (q) => LIVE(q.queryKey[0]) });
  }, [qc]);
  const timer = useRef<number | undefined>(undefined);
  const soon = useCallback((delay = 300) => {
    clearTimeout(timer.current);
    timer.current = window.setTimeout(refresh, delay);
  }, [refresh]);

  // live updates: gateway SSE (local) or Supabase Realtime (cloud)
  useEffect(
    () => api.subscribe(() => soon(), setConn, () => setSel(null)),
    [api, soon],
  );

  // after each refresh: drop a discharged bed, pick up a just-admitted one, keep a bed selected
  useEffect(() => {
    if (!patients.data) return;
    const ps = patients.data.patients; // server order (by bed)
    let s = sel;
    let t = tab;
    if (s && !ps.some((p) => p.pid === s)) s = null;
    if (pend.current && ps.some((p) => p.pid === pend.current)) {
      s = pend.current;
      pend.current = null;
    }
    if (s) t = unitOf(ps.find((p) => p.pid === s)!);
    if (!s) {
      // a tab the nurse opened stays open (also when empty); before that, fall back to any bed
      const p = ps.find((x) => unitOf(x) === t) || (tabChosen ? undefined : ps[0]);
      if (p) {
        s = p.pid;
        t = unitOf(p);
      }
    }
    if (s !== sel) setSel(s);
    if (t !== tab) setTab(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [patients.data]);

  // leaving a patient ends its replay
  useEffect(() => {
    if (rp && rp.pid !== sel) setRp(null);
  }, [sel, rp]);

  const value = useMemo<Dash>(() => ({
    api, cloud, S, loaded: !!patients.data, simStatus: simQ.data ?? null, sel, tab, tabEmpty, rp, setRp, conn, refresh, soon,
    select(pid) {
      setSel(pid);
      setTabEmpty(false);
      const p = S.patients.find((x) => x.pid === pid);
      if (p) setTab(unitOf(p));
    },
    chooseTab(t) {
      setTab(t);
      setTabChosen(true);
      const p = S.patients.find((x) => unitOf(x) === t);
      setSel(p ? p.pid : null);
      setTabEmpty(!p);
    },
    deselect: () => setSel(null),
    setPending(pid) {
      pend.current = pid;
    },
  }), [api, cloud, S, patients.data, simQ.data, sel, tab, tabEmpty, rp, conn, refresh, soon]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
