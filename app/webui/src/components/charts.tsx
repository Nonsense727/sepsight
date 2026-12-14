// Risk trend and NEWS2 charts (Chart.js via react-chartjs-2) with the dashboard's own canvas plugin:
// shaded "next 6 h" zone, "Одоо HH:MM" line, dashed threshold with label, true-onset line (demo),
// ward next-due marker. The x window is anchored at the gateway clock and moves only when data arrives.
import {
  BarController, BarElement, Chart as ChartJS, Filler, LinearScale, LineController, LineElement, PointElement,
  ScatterController, Tooltip, type ChartData, type ChartType, type ChartOptions, type Plugin, type TooltipItem,
} from "chart.js";
import { Chart } from "react-chartjs-2";
import { css } from "@/lib/css";
import { hm } from "@/lib/format";
import { t } from "@/lib/i18n";
import type { Forecast, Level, Score } from "@/lib/types";

ChartJS.register(LineController, BarController, ScatterController, LineElement, PointElement, BarElement, LinearScale, Filler, Tooltip);

export interface ZoneOpts {
  t0: number; // ms of hour 0 (first_ts)
  thr?: number | null; // threshold in %
  label?: string; // text in the shaded future zone
  now?: string; // "Одоо" / "Тэр үед"
  truth?: number | null; // true sepsis onset hour (demo)
  due?: number | null; // ward: next measurement due (hours)
}

declare module "chart.js" {
  interface PluginOptionsByType<TType extends ChartType> {
    zone?: ZoneOpts;
  }
}

/** css() colour with alpha (css() returns "rgb(r, g, b)"). */
const alpha = (c: string, a: number) => {
  const [r, g, b] = c.match(/[\d.]+/g) ?? ["0", "0", "0"];
  return `rgba(${r}, ${g}, ${b}, ${a})`;
};
const FONT = "Inter,system-ui,sans-serif";

/** Small filled label: white text on a coloured pill. */
function pill(ctx: CanvasRenderingContext2D, text: string, x: number, y: number, bg: string, align: "left" | "right") {
  ctx.font = `600 11px ${FONT}`;
  const w = ctx.measureText(text).width + 10;
  const x0 = align === "right" ? x - w : x;
  ctx.fillStyle = bg;
  ctx.beginPath();
  ctx.roundRect(x0, y, w, 18, 4);
  ctx.fill();
  ctx.fillStyle = "#fff";
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.fillText(text, x0 + 5, y + 9.5);
}

const ZONE: Plugin<"line" | "bar", ZoneOpts> = {
  id: "zone",
  afterDatasetsDraw(c, _a, o) {
    const { ctx, chartArea: a, scales: { x, y } } = c;
    ctx.save();
    if (o.thr != null) {
      const ty = y.getPixelForValue(o.thr);
      ctx.strokeStyle = css("--bad");
      ctx.lineWidth = 1.25;
      ctx.setLineDash([5, 4]);
      ctx.beginPath();
      ctx.moveTo(a.left, ty);
      ctx.lineTo(a.right, ty);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.font = `600 11px ${FONT}`;
      ctx.fillStyle = css("--bad");
      ctx.textAlign = "right";
      ctx.textBaseline = "bottom";
      ctx.fillText(t("босго {x}%", { x: o.thr.toFixed(1) }), a.right - 4, ty - 4);
    }
    if (o.truth != null && o.truth >= x.min && o.truth <= x.max) {
      const tx = x.getPixelForValue(o.truth);
      const bad = css("--bad");
      ctx.strokeStyle = bad;
      ctx.lineWidth = 2;
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.moveTo(tx, a.top);
      ctx.lineTo(tx, a.bottom);
      ctx.stroke();
      const right = tx > a.right - 110;
      pill(ctx, t("Сепсис (бодит)"), right ? tx - 4 : tx + 4, a.bottom - 24, bad, right ? "right" : "left");
    }
    ctx.restore();
  },
  beforeDatasetsDraw(c, _a, o) {
    const { ctx, chartArea: a, scales: { x } } = c;
    const now = (c.options.scales!.x!.min as number) + 6;
    const n = x.getPixelForValue(now);
    ctx.save();
    // the next 6 h: a quiet tinted zone
    ctx.fillStyle = alpha(css("--acc"), 0.06);
    ctx.fillRect(n, a.top, a.right - n, a.bottom - a.top);
    ctx.font = `500 11px ${FONT}`;
    ctx.fillStyle = css("--mut");
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    if (o.label) ctx.fillText(o.label, n + 8, a.top + 6);
    if (o.due != null && o.due > x.min && o.due < x.max) {
      const dx = x.getPixelForValue(o.due);
      ctx.strokeStyle = css("--acc");
      ctx.lineWidth = 1.5;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(dx, a.top);
      ctx.lineTo(dx, a.bottom);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = css("--acc");
      ctx.font = `600 11px ${FONT}`;
      ctx.textBaseline = "bottom";
      ctx.fillText(hm(new Date(o.t0 + o.due * 3600e3)), dx + 4, a.bottom - 4);
    }
    // "now"
    ctx.strokeStyle = alpha(css("--ink"), 0.55);
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(n, a.top);
    ctx.lineTo(n, a.bottom);
    ctx.stroke();
    ctx.fillStyle = css("--ink");
    ctx.font = `600 11px ${FONT}`;
    ctx.textAlign = "right";
    ctx.textBaseline = "top";
    ctx.fillText((o.now || t("Одоо")) + " " + hm(new Date(o.t0 + now * 3600e3)), n - 6, a.top + 6);
    ctx.restore();
  },
};
const PLUGINS = [ZONE] as Plugin[];

// 6 h forecast fallback: flat from the last risk, 80 % band = per-horizon 10th/90th pct of the logit change
// on hospital B (scripts/forecast_backtest.py; a damped trend did not beat this).
const FQ: [number, number][] = [[0, 0], [-0.2675, 0.2612], [-0.375, 0.3561], [-0.453, 0.4328], [-0.5144, 0.4915], [-0.5659, 0.5419], [-0.6121, 0.5872]];

interface FcPoint { x: number; m: number; lo: number; hi: number } // risk in %

/** Forecast points (in %), anchored at the last score. Uses the gateway forecast when it sent one. */
export function forecastPoints(s: Score | undefined, fc: Forecast | null | undefined): FcPoint[] {
  if (!s) return [];
  if (fc?.points?.length) {
    const pts = [...fc.points].sort((a, b) => a.h - b.h);
    return [{ x: fc.from_hour, m: s.risk * 100, lo: s.risk * 100, hi: s.risk * 100 },
      ...pts.map((p) => ({ x: fc.from_hour + p.h, m: p.mid * 100, lo: p.lo * 100, hi: p.hi * 100 }))];
  }
  const r = Math.min(Math.max(s.risk, 1e-4), 1 - 1e-4);
  const z = Math.log(r / (1 - r));
  const sg = (v: number) => 100 / (1 + Math.exp(-v));
  return FQ.map(([lo, hi], k) => ({ x: s.hour + k, m: s.risk * 100, lo: sg(z + lo), hi: sg(z + hi) }));
}

function xScale(nowH: number, tl: (h: number) => string) {
  return {
    type: "linear" as const, min: nowH - 6, max: nowH + 6,
    ticks: { stepSize: 1, autoSkip: true, maxTicksLimit: 13, color: css("--mut"), font: { size: 11, family: FONT }, padding: 6, callback: (v: string | number) => (Number.isInteger(v) ? tl(+v) : "") },
    grid: { display: false },
    border: { color: css("--line") },
  };
}

const tip = () => ({
  backgroundColor: css("--sf"), borderColor: css("--line"), borderWidth: 1, titleColor: css("--ink"), bodyColor: css("--ink"),
  titleFont: { size: 12, weight: 600, family: FONT }, bodyFont: { size: 12, family: FONT }, padding: 8, cornerRadius: 8, displayColors: false, caretSize: 0,
});

interface Common {
  scores: Score[];
  t0: number;
  nowH: number;
  replay: boolean;
  truth: number | null;
}

export function RiskChart({ scores, t0, nowH, replay, truth, mlHours, thr, fc }: Common & { mlHours: Set<number | null | undefined>; thr: number; fc: FcPoint[] }) {
  const tl = (h: number) => hm(new Date(t0 + h * 3600e3));
  const win = scores.filter((x) => x.hour >= nowH - 7);
  const ymax = Math.min(100, Math.ceil(Math.max(thr * 250, ...win.map((x) => x.risk * 115), ...fc.map((f) => f.hi * 1.05)) / 5) * 5);
  const pt = (x: Score) => ({ x: x.hour, y: +(x.risk * 100).toFixed(2) });
  const acc = css("--acc");
  const data = {
    datasets: [
      { label: "risk", data: scores.map(pt), borderColor: acc, backgroundColor: alpha(acc, 0.1), fill: "origin", borderWidth: 2, pointRadius: 2.5, pointHoverRadius: 5, pointBackgroundColor: acc, pointBorderWidth: 0, tension: 0.3 },
      { label: "ml", type: "scatter", data: scores.filter((x) => mlHours.has(x.hour)).map(pt), pointRadius: 6, pointHoverRadius: 7, pointBackgroundColor: css("--bad"), pointBorderColor: css("--sf"), pointBorderWidth: 2 },
      { label: "hi", data: fc.map((f) => ({ x: f.x, y: +f.hi.toFixed(2) })), borderWidth: 0, pointRadius: 0, fill: "+1", backgroundColor: alpha(acc, 0.16), tension: 0.3 },
      { label: "lo", data: fc.map((f) => ({ x: f.x, y: +f.lo.toFixed(2) })), borderWidth: 0, pointRadius: 0, fill: false, tension: 0.3 },
      { label: "fc", data: fc.map((f) => ({ x: f.x, y: +f.m.toFixed(2), lo: f.lo, hi: f.hi })), borderColor: acc, borderDash: [5, 4], borderWidth: 2, pointRadius: 0, fill: false, order: -1 },
    ],
  } as unknown as ChartData<"line">;
  const options: ChartOptions<"line"> = {
    responsive: true, maintainAspectRatio: false, animation: false, interaction: { mode: "index", intersect: false },
    scales: {
      x: xScale(nowH, tl),
      y: { min: 0, max: ymax, ticks: { color: css("--mut"), font: { size: 11, family: FONT }, maxTicksLimit: 6, callback: (v) => v + "%" }, grid: { color: css("--grid") }, border: { display: false } },
    },
    plugins: {
      legend: { display: false },
      zone: { t0, thr: thr * 100, label: t("таамаг"), now: replay ? t("Тэр үед") : t("Одоо"), truth },
      tooltip: {
        ...tip(),
        filter: (c) => c.datasetIndex === 0 || (c.datasetIndex === 4 && c.dataIndex > 0),
        callbacks: {
          title: (c: TooltipItem<"line">[]) => tl(Math.round(c[0].parsed.x ?? 0)),
          label: (c) => {
            const raw = c.raw as { lo: number; hi: number };
            return c.datasetIndex === 4
              ? t("Таамаг {v}% (80%: {lo}–{hi}%)", { v: (c.parsed.y ?? 0).toFixed(1), lo: raw.lo.toFixed(1), hi: raw.hi.toFixed(1) })
              : t("Эрсдэл {v}%", { v: (c.parsed.y ?? 0).toFixed(1) });
          },
        },
      },
    },
  };
  return <Chart type="line" data={data} options={options} plugins={PLUGINS} role="img" aria-label={t("Эрсдэлийн чиг (ML)")} />;
}

export function NewsChart({ scores, t0, nowH, replay, truth, due, ward }: Common & { due: number | null; ward: boolean }) {
  const tl = (h: number) => hm(new Date(t0 + h * 3600e3));
  const win = scores.filter((x) => x.hour >= nowH - 7);
  const col: Record<Level, string> = { none: css("--ok"), low: css("--ok"), medium: css("--warn"), high: css("--bad") };
  const ymax = Math.max(8, ...win.map((x) => x.news2 + 1));
  const data = {
    datasets: [{
      label: "news2", data: scores.map((x) => ({ x: x.hour, y: x.news2 })), backgroundColor: scores.map((x) => col[x.level]),
      borderRadius: 3, barThickness: "flex", maxBarThickness: 22, minBarLength: 3,
    }],
  } as unknown as ChartData<"bar">;
  const options: ChartOptions<"bar"> = {
    responsive: true, maintainAspectRatio: false, animation: false, interaction: { mode: "index", intersect: false },
    scales: {
      x: { ...xScale(nowH, tl), offset: false },
      y: { min: 0, max: ymax, ticks: { color: css("--mut"), font: { size: 11, family: FONT }, stepSize: 2 }, grid: { color: css("--grid") }, border: { display: false } },
    },
    plugins: {
      legend: { display: false },
      zone: {
        t0, due, now: replay ? t("Тэр үед") : t("Одоо"), truth,
        label: replay ? "" : ward ? t("дараагийн хэмжилт") : t("ирэх 6 цаг"),
      },
      tooltip: { ...tip(), callbacks: { title: (c) => tl(Math.round(c[0].parsed.x ?? 0)), label: (c) => `NEWS2 ${c.parsed.y}` } },
    },
  };
  return <Chart type="bar" data={data} options={options} plugins={PLUGINS} role="img" aria-label={t("NEWS2 оноо")} />;
}
