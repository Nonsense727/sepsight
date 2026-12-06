"""Descriptive operating point: on the evaluation subset itself, set the threshold so that hourly
recall is exactly the target (default 80%), then report false-positive burden and early warning.
This answers "how many false alarms at 80% sensitivity" and is NOT used to choose models.

Usage: python -I scripts/fixed_recall.py <dev|test> <out_csv> name=model[+model] [...]
"""
import importlib.util, sys
from pathlib import Path
import numpy as np, pandas as pd
_s = importlib.util.spec_from_file_location("es", Path(__file__).with_name("eval_suite.py"))
es = importlib.util.module_from_spec(_s); _s.loader.exec_module(es)

def main(which, out_csv, specs, target=0.80):
    rows = []
    for spec in specs:
        name, models = spec.split("=")
        B = es.combined(models.split("+"), "predictions_B.parquet")
        odd = B.patient_id.str[1:].astype(int) % 2 == 1
        S = B[odd if which == "test" else ~odd].reset_index(drop=True)
        S["new_pid"] = S.patient_id.ne(S.patient_id.shift()).to_numpy()
        pos = np.sort(S.risk[S.SepsisLabel == 1].to_numpy())[::-1]
        thr = pos[int(np.ceil(target * len(pos))) - 1]
        rows.append({"model": name, "subset": f"B-{which}", "threshold_at_80_recall": round(float(thr), 4),
                     **es.policy_metrics(S, thr)})
    out = pd.DataFrame(rows); out.to_csv(out_csv, index=False)
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
    print(out[["model", "hourly_recall_pct", "FP_hours_per_patient_day", "nonseptic_alerted_pct",
               "lenient_sens_pct", "early_warning_h_median", "false_eps_per_bed_day"]].to_string(index=False))

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
