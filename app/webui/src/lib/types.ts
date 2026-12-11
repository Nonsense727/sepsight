// Shapes returned by the edge gateway (app/edge/server.py) and by the Supabase cloud copy.

export type Level = "none" | "low" | "medium" | "high";
export type Unit = "icu" | "ward";

export interface Driver {
  feature: string;
  shap: number;
  value: number | string | null;
}

export interface Score {
  hour: number;
  ts: string;
  risk: number;
  news2: number;
  level: Level;
  news: { parts?: Record<string, number>; missing?: string[] } | null;
  drivers: Driver[];
  forecast?: ForecastPoint[] | null; // forecaster model, 1..6 h ahead (gateway only)
}

export interface PatientRow {
  pid: string;
  bed: string;
  age: number | null;
  gender: number | null;
  mode: string; // "ward" or monitor ("icu")
  next_due: string | null;
  open_alerts: number;
  risk_hist: number[];
  latest: Record<string, unknown>;
  score: Score | null;
}

export interface PatientsResp {
  clock: string | null;
  threshold: number;
  isbar_auto?: boolean;
  patients: PatientRow[];
}

export interface Alert {
  id: number;
  pid: string;
  kind: string; // ml | news2 | overdue
  message: string;
  ts: string;
  hour?: number | null;
  level?: string | null;
  status: string;
}

export interface ForecastPoint {
  h: number;
  mid: number;
  lo: number;
  hi: number;
}
export interface Forecast {
  from_hour: number;
  points: ForecastPoint[];
}

export interface Truth {
  septic: boolean;
  onset_hour: number | null;
}

export type Series = Record<string, Record<string, number>>;

export interface PatientDetail {
  patient: Record<string, unknown>;
  first_ts: string;
  series: Series;
  scores: Score[];
  alerts: Alert[];
  notes?: Note[];
  truth?: Truth | null;
  forecast?: Forecast | null;
}

export interface Explanation {
  summary?: string;
  evidence?: { feature: string; observation: string }[];
  monitoring?: string;
  citations?: { title: string }[];
  source?: string;
  problems?: string[];
  latency_ms?: number;
  cached?: boolean;
  hour?: number;
  error?: string;
}

export interface Isbar {
  identify: string;
  situation: string;
  background: string;
  assessment: string;
  recommendation: string;
  shift?: string;
  source?: string;
  problems?: string[];
  end_ts?: string;
}

export interface HandoverRow {
  pid: string;
  bed: string;
  mode: string;
  report: Isbar | null;
}

export interface SimStatus {
  enabled: boolean;
  units?: Record<string, { beds: number; used: number }>;
}

export interface CatalogRow {
  pid: string;
  age: number;
  sex: string;
  hours: number;
  septic: boolean | number;
  state: string | null;
}

export interface Catalog {
  rows: CatalogRow[];
  total: number;
  page: number;
  size: number;
}

export interface Observation {
  pid: string;
  values: Record<string, number>;
  supp_o2: boolean | null;
  avpu: string | null;
  o2_device: string | null;
  note: string | null;
  source: "nurse";
}
export interface Note {
  id: number;
  ts: string;
  hour: number;
  text: string;
  source: string;
}
