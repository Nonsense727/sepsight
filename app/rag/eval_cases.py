"""RAG evaluation on 30 ML alerts (15 in septic patients, 15 false alarms) + a clinician rating sheet.

Cases: hospital-B test patients (odd ids, never used for training or tuning). Each patient is replayed
hour by hour through the gateway's own HL7 path (ADT + ORU -> Gateway.admit/observe, in-process, no
network) until its first ML alert; the alert is explained by the deployed RAG explainer (Gemini, code
checks, template fallback). No cloud sync, no patient names; 4 s between LLM calls (free quota).

Outputs
  results/rag_eval30.csv            one row per case, automatic checks
  results/rag_eval30_rating.xlsx    sheet for doctors: case data + explanation + 1-5 ratings
Usage: .venv/bin/python -m app.rag.eval_cases [N=30]
"""
import csv
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

os.environ["SUPABASE_URL"] = ""          # never sync evaluation runs to the cloud
os.environ["RAG_AUTO"] = "0"

import numpy as np
import pandas as pd

from .. import hl7
from ..codes import LABS, VITALS
from ..edge.server import Gateway
from ..mock_monitor import f32
from . import explain as rag

ROOT = Path(__file__).resolve().parents[2]
N = int(sys.argv[1]) if len(sys.argv) > 1 else 30
BASE = datetime(2026, 12, 1, 8, 0)


def candidates():
    """B-test patients likely to alert (old offline risk >= 0.05), shuffled, split by outcome."""
    ps = [pd.read_parquet(ROOT / f"results/{d}/predictions_B.parquet") for d in ("model_cap48_t103", "model_cap48_t102")]
    p = ps[0][["patient_id", "hour", "SepsisLabel"]].copy()
    p["risk"] = (ps[0].risk.to_numpy() + ps[1].risk.to_numpy()) / 2
    p = p[p.patient_id.str[1:].astype(int) % 2 == 1]
    g = p.groupby("patient_id").agg(mx=("risk", "max"), septic=("SepsisLabel", "max"), n=("hour", "size"))
    g = g[(g.mx >= 0.05) & (g.n <= 150)]
    rng = np.random.default_rng(2026)
    sep = list(rng.permutation(g[g.septic == 1].index))
    non = list(rng.permutation(g[g.septic == 0].index))
    return sep, non


def replay_until_alert(gw, pid, rec):
    """Feed the record as a monitor would; return (alert hour, onset hour or None) or None if no ML alert."""
    lab = rec.SepsisLabel.to_numpy()
    onset = int(np.argmax(lab)) + 6 if lab.any() else None
    for k, (_, r) in enumerate(rec.iterrows()):
        when = BASE + timedelta(hours=k)
        msgs = []
        if k == 0:
            unit_admit = when - timedelta(hours=float(r.ICULOS))
            hosp = None if pd.isna(r.HospAdmTime) else unit_admit + timedelta(seconds=round(float(r.HospAdmTime) * 3600))
            msgs.append(hl7.build_adt(f"{k:06d}a", pid, "BED01", "M" if r.Gender == 1 else "F", unit_admit, hosp, f32(r.Age), when, unit="ICU"))
        vals = {c: f32(r[c]) for c in (*VITALS, *LABS) if not pd.isna(r[c])}
        msgs.append(hl7.build_oru(f"{k:06d}o", pid, "BED01", when, vals, unit="ICU"))
        for msg in msgs:
            m = hl7.parse(msg)
            if m["type"].startswith("ADT"):
                gw.admit(m["pid"], m.get("bed"), m.get("sex"), m.get("unit_admit"), m.get("hosp_admit"),
                         m["values"].get("Age"), mode="icu", registered=m.get("when"))
            else:
                gw.observe(m["pid"], m["when"], m["values"], "monitor", bed=m.get("bed"))
        a = gw.db.execute("SELECT hour FROM alerts WHERE pid=? AND kind='ml' ORDER BY id LIMIT 1", (pid,)).fetchone()
        if a:
            return a["hour"], onset
    return None


def main():
    cols = ["patient_id", "hour", "ICULOS", "HospAdmTime", "Age", "Gender", "SepsisLabel", *VITALS, *LABS]
    sep, non = candidates()
    want = {"septic": N // 2, "nonseptic": N - N // 2}
    cases = []
    tmp = tempfile.mkdtemp()
    for group, pool in (("septic", sep), ("nonseptic", non)):
        got = 0
        for pid in pool:
            if got >= want[group]:
                break
            rec = pd.read_parquet(ROOT / "data/physionet2019.parquet", columns=cols,
                                  filters=[("patient_id", "==", pid)]).sort_values("hour").reset_index(drop=True)
            gw = Gateway(os.path.join(tmp, f"{pid}.db"))
            hit = replay_until_alert(gw, pid, rec)
            if not hit:
                continue
            hour, onset = hit
            got += 1
            cases.append((group, pid, hour, onset, gw))
            print(f"case {len(cases):2d} {group:9s} {pid} alert@{hour} onset={onset}", flush=True)
    rows = []
    for i, (group, pid, hour, onset, gw) in enumerate(cases, 1):
        ctx = rag.prepare(gw, pid, hour)
        g = rag.generate(ctx, gw.kb)
        lead = None if onset is None else onset - hour
        rows.append({
            "case": i, "group": group, "pid": pid, "alert_hour": hour,
            "truth": "сепсис болоогүй (худал дохио)" if onset is None else (f"сепсис {lead} цагийн дараа" if lead >= 0 else f"сепсис {-lead} цагийн өмнө эхэлсэн"),
            "risk_pct": ctx["эрсдэл_хувь"], "news2": f"{ctx['NEWS2']['нийт']} ({ctx['NEWS2']['түвшин']})",
            "drivers": "; ".join(f"{d['шинж']}: {d['утга']} ({d['нөлөө']})" for d in ctx["загварын_шалтгаан_SHAP"][:3]),
            "vitals": "; ".join(f"{k} {v['сүүлийн']}" for k, v in ctx["амин_үзүүлэлт_чиг"].items()),
            "source": g["source"], "passed": g["source"] != "template", "problems": "; ".join(g["problems"]),
            "latency_ms": g["latency_ms"], "summary": g["summary"],
            "evidence": "\n".join(f"• {e.get('feature')}: {e.get('observation')}" for e in g.get("evidence", [])),
            "monitoring": g.get("monitoring", ""), "citations": ", ".join(c["title"] for c in g["citations"]),
            "rejected_text": g.get("rejected_text", "")[:600],
        })
        print(f"{i:2d}/{len(cases)} {g['source']:30s} {rows[-1]['problems'][:90]}", flush=True)
        time.sleep(4)
    out = ROOT / "results/rag_eval30.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    write_sheet(rows)
    df = pd.DataFrame(rows)
    summary = {"cases": len(df), "llm_passed": int(df.passed.sum()),
               "by_group": df.groupby("group").passed.agg(["sum", "count"]).to_dict("index"),
               "by_source": df.source.value_counts().to_dict(),
               "problems": df[~df.passed].problems.value_counts().to_dict(),
               "latency_ms_median": float(df.latency_ms.median())}
    (ROOT / "results/rag_eval30_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(json.dumps(summary, ensure_ascii=False, indent=1))


def write_sheet(rows):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook()
    ws = wb.active
    ws.title = "Үнэлгээ"
    head = ["№", "Эрсдэл %", "NEWS2", "Гол шалтгаан (SHAP)", "Амин үзүүлэлт (сүүлийн)", "GenAI тайлбар",
            "Нотолгоо", "Хяналт (эмнэлгийн NEWS хүснэгт)", "Эх сурвалж",
            "Үнэн зөв (1–5)", "Ойлгомжтой (1–5)", "Сувилагчид хэрэгтэй (1–5)", "Буруу/аюултай зүйл бий юу (Тийм/Үгүй)", "Тайлбар, санал"]
    ws.append(head)
    for r in rows:
        ws.append([r["case"], r["risk_pct"], r["news2"], r["drivers"], r["vitals"],
                   r["summary"] if r["passed"] else "[LLM-ийн хариу шалгалтад унасан тул загвар текст] " + r["summary"],
                   r["evidence"], r["monitoring"], r["citations"], None, None, None, None, None])
    widths = [5, 9, 12, 38, 34, 60, 50, 40, 26, 11, 11, 13, 16, 30]
    fill = PatternFill("solid", fgColor="FFF4CC")
    for i, wdt in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = wdt
    for c in ws[1]:
        c.font = Font(bold=True)
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for c in row[9:14]:
            c.fill = fill
    ws.freeze_panes = "B2"
    n = len(rows) + 1
    dv = DataValidation(type="whole", operator="between", formula1="1", formula2="5", allow_blank=True,
                        error="1-ээс 5 хүртэлх бүхэл тоо оруулна уу")
    ws.add_data_validation(dv)
    dv.add(f"J2:L{n}")
    yn = DataValidation(type="list", formula1='"Тийм,Үгүй"', allow_blank=True)
    ws.add_data_validation(yn)
    yn.add(f"M2:M{n}")
    g = wb.create_sheet("Заавар")
    for line in [
        "SepSight: GenAI дохионы тайлбарын үнэлгээ (30 тохиолдол)",
        "",
        "Тохиолдол бүр нь сургалтад ороогүй эмнэлгийн (PhysioNet 2019, B) нэргүй өвчтөнд ML дохио гарсан цаг.",
        "Систем онош тавихгүй, эмчилгээ санал болгохгүй. Тайлбар нь сувилагчид 'яагаад дохио гарав' гэдгийг ойлгуулах зорилготой.",
        "",
        "Шар нүдийг бөглөнө үү (1 = маш муу, 5 = маш сайн):",
        "• Үнэн зөв: тайлбар нь хүснэгтийн тоо, шалтгаантай тохирч байна уу, буруу зүйл бичээгүй юу.",
        "• Ойлгомжтой: сувилагч хурдан уншиж ойлгох монгол хэл мөн үү.",
        "• Сувилагчид хэрэгтэй: дараагийн алхмаа шийдэхэд тус болох уу.",
        "• Буруу/аюултай зүйл: онош, эм, тун, худал баримт бичсэн бол 'Тийм' гэж тэмдэглээд Тайлбар хэсэгт бичнэ үү.",
        "",
        "'Хяналт' хэсгийг LLM бус код эмнэлгийн NEWS хүснэгтээс шууд хуулдаг.",
        "Тохиолдлын тал нь сепсис болсон, тал нь болоогүй (худал дохио) өвчтөн. Аль нь болохыг үнэлгээ дууссаны дараа хэлнэ.",
    ]:
        g.append([line])
    g.column_dimensions["A"].width = 120
    wb.save(ROOT / "results/rag_eval30_rating.xlsx")


if __name__ == "__main__":
    main()
