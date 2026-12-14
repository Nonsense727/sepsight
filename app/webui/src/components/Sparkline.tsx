// Small SVG trend lines: the bed-row risk sparkline and the vital-tile sparkline with its normal band.
import { css } from "@/lib/css";

/** Risk history of a bed (last 24 scores), with the alert threshold as a dashed line. */
export function RiskSpark({ vals, w, h, color, thr }: { vals: (number | null)[]; w: number; h: number; color: string; thr?: number }) {
  const v = vals.map((x) => (x == null ? null : +x));
  const ok = v.filter((x): x is number => x != null);
  if (ok.length < 2) return <svg width={w} height={h} aria-hidden="true" />;
  let lo = Math.min(...ok);
  let hi = Math.max(...ok);
  if (thr != null) {
    lo = Math.min(lo, 0);
    hi = Math.max(hi, thr * 1.6);
  }
  if (hi - lo < 1e-9) hi = lo + 1;
  const X = (i: number) => 2 + (i * (w - 4)) / (v.length - 1);
  const Y = (x: number) => h - 3 - ((x - lo) / (hi - lo)) * (h - 6);
  const pts = v.map((x, i) => (x == null ? null : `${X(i).toFixed(1)},${Y(x).toFixed(1)}`)).filter(Boolean).join(" ");
  const last = v.length - 1 - [...v].reverse().findIndex((x) => x != null);
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" aria-hidden="true">
      {thr != null && (
        <line x1="0" x2={w} y1={Y(thr).toFixed(1)} y2={Y(thr).toFixed(1)} stroke={css("--bad")} strokeDasharray="3 3" strokeWidth="1" />
      )}
      <polyline points={pts} fill="none" stroke={color} strokeWidth="1.8" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      <circle cx={X(last)} cy={Y(v[last]!)} r="2.5" fill={color} />
    </svg>
  );
}

/** One vital over the given hours, on top of its normal band (green). */
export function VitalSpark({ src, hours, band, color }: { src: Record<string, number>; hours: number[]; band: [number, number]; color: string }) {
  const W = 300;
  const Hh = 64;
  const pts = hours.map((h) => [h, src[h]] as const).filter(([, v]) => v != null) as [number, number][];
  if (!pts.length) return <svg className="block h-auto w-full" viewBox={`0 0 ${W} ${Hh}`} aria-hidden="true" />;
  const vals = pts.map((p) => +p[1]);
  let lo = Math.min(band[0], ...vals);
  let hi = Math.max(band[1], ...vals);
  const pad = (hi - lo) * 0.12 || 1;
  lo -= pad;
  hi += pad;
  const x0 = hours[0];
  const x1 = hours[hours.length - 1] || 1;
  const X = (h: number) => 6 + ((h - x0) / Math.max(1, x1 - x0)) * (W - 12);
  const Y = (v: number) => Hh - 4 - ((v - lo) / (hi - lo)) * (Hh - 8);
  const line = pts.map(([h, v]) => `${X(h).toFixed(1)},${Y(v).toFixed(1)}`).join(" ");
  return (
    <svg className="block h-auto w-full" viewBox={`0 0 ${W} ${Hh}`} aria-hidden="true">
      <rect x="0" y={Y(band[1]).toFixed(1)} width={W} height={(Y(band[0]) - Y(band[1])).toFixed(1)} fill={css("--ok")} fillOpacity={0.09} />
      <polyline points={line} fill="none" stroke={color} strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" />
      {pts.length <= 40 && pts.map(([h, v]) => <circle key={h} cx={X(h).toFixed(1)} cy={Y(v).toFixed(1)} r="2.2" fill={color} />)}
    </svg>
  );
}
