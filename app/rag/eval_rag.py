"""Batch evaluation of the alert explainer on the first N ML alerts of a replay database.

Writes a CSV for clinician rating (faithfulness / usefulness / language, 1-5) and prints how often
the LLM answer passed the code checks. Each call uses the free LLM quota: keep N small (default 30).
Usage: .venv/bin/python -m app.rag.eval_rag [app/edge/edge.db] [N] [out.csv]
"""
import csv
import sys
import time

from ..edge.server import Gateway
from . import explain as rag

db = sys.argv[1] if len(sys.argv) > 1 else "app/edge/edge.db"
n = int(sys.argv[2]) if len(sys.argv) > 2 else 30
out = sys.argv[3] if len(sys.argv) > 3 else "results/rag_eval.csv"
gw = Gateway(db)
rows = gw.db.execute("SELECT pid, hour FROM alerts WHERE kind='ml' ORDER BY id LIMIT ?", (n,)).fetchall()
res = []
for r in rows:
    g = rag.generate(rag.prepare(gw, r["pid"], r["hour"]), gw.kb)
    res.append({"bed_hour": f"{r['pid']}@{r['hour']}", "source": g["source"], "problems": "; ".join(g["problems"]),
                "latency_ms": g["latency_ms"], "summary": g["summary"],
                "evidence": " | ".join(f"{e.get('feature')}: {e.get('observation')}" for e in g.get("evidence", [])),
                "monitoring": g.get("monitoring", ""), "citations": ", ".join(c["id"] for c in g["citations"]),
                "rating_faithful_1to5": "", "rating_useful_1to5": "", "rating_language_1to5": ""})
    print(f"{len(res):3d}/{len(rows)} {res[-1]['source']:28s} {res[-1]['problems'][:80]}", flush=True)
    time.sleep(4)   # stay under free-tier requests-per-minute
with open(out, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(res[0]))
    w.writeheader()
    w.writerows(res)
llm = sum(r["source"] != "template" for r in res)
print(f"\n{llm}/{len(res)} LLM answers passed the checks; the rest fell back to the template. -> {out}")
