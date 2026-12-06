"""Final, one-time evaluation on B-test (odd patient ids of hospital B).

Each candidate = mean probability of one or more saved models.
Thresholds come from A cross-validation scores only:
  * utility-optimal threshold (for the official utility)
  * alert threshold where <= 30% of A's non-septic patients are ever alerted, with a 12 h refractory
    period for notifications (the alert policy recommended earlier)

Usage: python -I scripts/final_eval.py <out_json> name=modelA+modelB [name=...]
"""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score


def _load(name):
    s = importlib.util.spec_from_file_location(name, Path(__file__).with_name(f"{name}.py"))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


tl, al = _load("train_lgbm"), _load("alert_logic")


def combined(models, fname):
    ds = [pd.read_parquet(f"results/model_{m}/{fname}").sort_values(["patient_id", "hour"]).reset_index(drop=True)
          for m in models]
    out = ds[0][["patient_id", "hour", "SepsisLabel"]].copy()
    out["risk"] = np.mean([d.risk.to_numpy() for d in ds], axis=0)
    return out


def main(out_path, specs):
    res = {}
    for spec in specs:
        name, models = spec.split("=")
        models = models.split("+")
        A, B = combined(models, "oof_A.parquet"), combined(models, "predictions_B.parquet")
        test = B[B.patient_id.str[1:].astype(int) % 2 == 1].reset_index(drop=True)
        tsA = tl.t_sepsis_per_row(A)
        thr_u, _ = tl.best_threshold(A.hour.to_numpy(), tsA, A.risk.to_numpy())
        Ap = al.prep_df(A)
        grid = np.unique(np.quantile(A.risk, np.linspace(0.70, 0.998, 45)))
        ok = [t for t in grid if al.metrics(Ap, al.trigger(Ap, t, 1))["nonseptic_alerted_pct"] <= 30]
        thr_a = float(min(ok))
        Tp = al.prep_df(test)
        tsT = tl.t_sepsis_per_row(test)
        res[name] = {
            "models": models,
            "B_test_patients": int(test.patient_id.nunique()),
            "B_test_AUROC": round(float(roc_auc_score(test.SepsisLabel, test.risk)), 4),
            "B_test_AUPRC": round(float(average_precision_score(test.SepsisLabel, test.risk)), 4),
            "B_test_utility": round(tl.normalized_utility(test.hour.to_numpy(), tsT, test.risk.to_numpy() >= thr_u), 4),
            "utility_threshold": round(float(thr_u), 4),
            "alert_threshold(A nonseptic<=30%)": round(thr_a, 4),
            "B_test_alert_policy": al.metrics(Tp, al.trigger(Tp, thr_a, 1), with_notif=True),
        }
        print(name, json.dumps(res[name], ensure_ascii=False), flush=True)
    Path(out_path).write_text(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
