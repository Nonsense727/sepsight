// Display preferences: day / night theme and Mongolian / English text. Both are kept in localStorage;
// changing one remounts the dashboard (App bumps its key), so module-level reads here stay simple.
import { EN } from "./en";

export type Theme = "light" | "dark";
export type Lang = "mn" | "en";

export let theme: Theme =
  (localStorage.getItem("sepsight-theme") as Theme | null) ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
export let lang: Lang = localStorage.getItem("sepsight-lang") === "en" ? "en" : "mn";

export function applyPrefs() {
  document.documentElement.dataset.theme = theme;
  document.documentElement.lang = lang;
}
export function setTheme(t: Theme) {
  theme = t;
  localStorage.setItem("sepsight-theme", t);
  applyPrefs();
}
export function setLang(l: Lang) {
  lang = l;
  localStorage.setItem("sepsight-lang", l);
  applyPrefs();
}

/** UI text: the Mongolian string is the key; English comes from en.ts. {name} placeholders are filled from v. */
export function t(mn: string, v?: Record<string, string | number>): string {
  let s = lang === "en" ? EN[mn] ?? mn : mn;
  if (v) for (const [k, x] of Object.entries(v)) s = s.replaceAll(`{${k}}`, String(x));
  return s;
}

const LV: Record<string, string> = { "эрсдэлгүй": "no risk", "бага": "low", "дунд": "medium", "өндөр": "high" };
/** Alert text written by the gateway (app/edge/server.py, three fixed templates) in the chosen language. */
export function alertText(m: string): string {
  if (lang !== "en") return m;
  return m
    .replace(/^Сепсисийн эрсдэл (\S+) \(босго (\S+)\)$/, "Sepsis risk $1 (threshold $2)")
    .replace(/^NEWS2 = (\d+) \((\S+)\)$/, (_s, n, l) => `NEWS2 = ${n} (${LV[l] ?? l})`)
    .replace(/^Хэмжилт хоцорсон: (.+)-д хийх байсан$/, "Vitals overdue: were due $1");
}
