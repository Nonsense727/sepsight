// Data access. LOCAL talks to the edge gateway (/api/*, SSE /api/events); cloud mode reads the
// Supabase copy with the public anon key (read-only by RLS) and listens to Supabase Realtime.
import type { SupabaseClient } from "@supabase/supabase-js";
import { t } from "./i18n";
import type {
  Alert, Catalog, Explanation, HandoverRow, Isbar, Observation, PatientDetail, PatientsResp, SimStatus,
} from "./types";

export interface Api {
  patients(): Promise<PatientsResp>;
  patient(pid: string): Promise<PatientDetail | null>;
  alerts(): Promise<Alert[]>;
  ack(id: number): Promise<unknown>;
  explain(pid: string): Promise<Explanation>;
  cachedExplain(pid: string): Promise<Explanation | null>;
  observe(body: Observation): Promise<boolean>;
  /** Calls onChange on every data change; returns an unsubscribe function. */
  subscribe(onChange: () => void, onStatus: (on: boolean) => void, onReset: () => void): () => void;
}

export const CLOUD =
  new URLSearchParams(location.search).has("cloud") ||
  document.querySelector<HTMLMetaElement>('meta[name="sepsight-mode"]')?.content === "cloud";

const enc = encodeURIComponent;
const getJson = async <T>(url: string): Promise<T> => {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
};
const post = (url: string, body?: unknown) =>
  fetch(url, body === undefined ? { method: "POST" } : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });

export const LOCAL: Api = {
  patients: () => getJson("/api/patients"),
  patient: async (pid) => {
    const r = await fetch("/api/patients/" + enc(pid));
    return r.ok ? r.json() : null;
  },
  alerts: () => getJson("/api/alerts"),
  ack: (id) => post(`/api/alerts/${id}/ack`),
  explain: async (pid) => {
    const r = await fetch(`/api/patients/${enc(pid)}/explain`);
    return r.ok ? r.json() : { error: t("Тайлбар гаргаж чадсангүй") };
  },
  cachedExplain: async (pid) => {
    const r = await fetch(`/api/patients/${enc(pid)}/explain?cached_only=true`);
    return r.ok ? r.json() : null;
  },
  observe: async (body) => (await post("/api/observations", body)).ok,
  subscribe(onChange, onStatus, onReset) {
    const es = new EventSource("/api/events");
    es.onopen = () => onStatus(true);
    es.onerror = () => onStatus(false);
    es.onmessage = (ev) => {
      try {
        if (JSON.parse(ev.data).kind === "reset") onReset();
      } catch { /* not JSON: still a change */ }
      onChange();
    };
    return () => es.close();
  },
};

// ---- local-only endpoints (simulator, ISBAR handover) ----
export const sim = {
  status: () => getJson<SimStatus>("/api/sim"),
  catalog: (prm: URLSearchParams) => getJson<Catalog>("/api/sim/catalog?" + prm),
  admit: async (pid: string, unit: string) => {
    const r = await post("/api/sim/admit", { pid, unit });
    const j = await r.json().catch(() => ({}));
    return { ok: r.ok, bed: j.bed as string | undefined, detail: j.detail as string | undefined };
  },
  discharge: async (pid: string) => (await post("/api/sim/discharge/" + enc(pid))).ok,
};

export const isbar = {
  get: async (pid: string): Promise<Isbar | null> => {
    const r = await fetch(`/api/patients/${enc(pid)}/isbar`);
    return r.ok ? r.json() : null;
  },
  make: async (pid: string): Promise<Isbar | null> => {
    const r = await post(`/api/patients/${enc(pid)}/isbar`);
    return r.ok ? r.json() : null;
  },
  handover: () => getJson<HandoverRow[]>("/api/isbar"),
  all: async () => (await post("/api/isbar/all")).json() as Promise<{ queued: number }>,
};

// ---- cloud (Supabase) ----
export function cloudApi(sb: SupabaseClient): Api {
  const q = async <T>(p: PromiseLike<{ data: T | null; error: unknown }>): Promise<T> => {
    const { data, error } = await p;
    if (error) throw error;
    return data as T;
  };
  type Row = Record<string, any>;
  const api: Api = {
    async patients() {
      const [ps, meta] = await Promise.all([
        q<Row[]>(sb.from("patient_status").select("*")),
        q<Row[]>(sb.from("meta").select("*")),
      ]);
      const m = Object.fromEntries(meta.map((r) => [r.key, r.value]));
      const pids = ps.map((p) => p.pid as string);
      const hist: Record<string, number[]> = {};
      if (pids.length) {
        const sc = await q<Row[]>(
          sb.from("scores").select("pid,hour,risk").in("pid", pids).order("hour", { ascending: false }).limit(24 * pids.length),
        );
        for (const r of sc) {
          const a = (hist[r.pid] ??= []);
          if (a.length < 24) a.unshift(r.risk);
        }
      }
      return {
        clock: m.clock || null,
        threshold: m.threshold ?? 0.0982,
        patients: ps.map((p) => ({
          pid: p.pid, bed: p.bed, age: p.age, gender: p.gender, mode: p.mode, next_due: p.next_due,
          open_alerts: p.open_alerts, latest: p.latest || {}, risk_hist: hist[p.pid] || [],
          score: p.hour == null ? null : {
            hour: p.hour, ts: p.ts, risk: p.risk, news2: p.news2, level: p.level, news: p.news, drivers: p.drivers,
          },
        })),
      };
    },
    async patient(pid) {
      const [pr, vs, sc, al] = await Promise.all([
        q<Row[]>(sb.from("patients").select("*").eq("pid", pid)),
        q<Row[]>(sb.from("vitals_hourly").select("hour,vals").eq("pid", pid)),
        q<Row[]>(sb.from("scores").select("hour,ts,risk,news2,level,news,drivers").eq("pid", pid).order("hour")),
        q<Row[]>(sb.from("alerts").select("*").eq("pid", pid).order("id")),
      ]);
      if (!pr.length) return null;
      const series: Record<string, Record<string, number>> = {};
      for (const v of vs) for (const [k, x] of Object.entries(v.vals || {})) (series[k] ??= {})[v.hour] = x as number;
      return { patient: pr[0], first_ts: pr[0].first_ts, series, scores: sc as any, alerts: al as any };
    },
    // the feed shows only alerts of patients still admitted: the caller filters by the bed list
    alerts: async () =>
      q<Alert[]>(sb.from("alerts").select("*").eq("status", "open").order("id", { ascending: false }).limit(200)),
    ack: async () => undefined,
    observe: async () => false,
    async cachedExplain(pid) {
      const r = await api.explain(pid);
      return r.error ? null : r;
    },
    async explain(pid) {
      const r = await q<Row[]>(sb.from("explanations").select("payload,hour").eq("pid", pid).order("hour", { ascending: false }).limit(1));
      return r.length
        ? { ...r[0].payload, hour: r[0].hour, cached: true }
        : { error: t("Тайлбар алга (edge дээр гаргана)") };
    },
    subscribe(onChange, onStatus) {
      const ch = sb
        .channel(`sepsight-${Math.random().toString(36).slice(2)}`) // own topic: a re-subscribe never reuses a closing channel
        .on("postgres_changes", { event: "*", schema: "public" }, () => onChange())
        .subscribe((st) => onStatus(st === "SUBSCRIBED"));
      return () => void sb.removeChannel(ch);
    },
  };
  return api;
}

const loadScript = (src: string) =>
  new Promise<void>((ok, no) => {
    const s = document.createElement("script");
    s.src = src;
    s.onload = () => ok();
    s.onerror = () => no(new Error(src));
    document.head.append(s);
  });

/** Cloud mode: read cloud-config.js (url + public anon key) and connect to Supabase. */
export async function initCloud(): Promise<Api> {
  await loadScript("cloud-config.js");
  const c = (window as unknown as { SEPSIGHT_CLOUD?: { url?: string; anonKey?: string } }).SEPSIGHT_CLOUD || {};
  if (!c.url || !c.anonKey) throw new Error(t("Supabase тохиргоо алга"));
  const { createClient } = await import("@supabase/supabase-js");
  return cloudApi(createClient(c.url, c.anonKey));
}
