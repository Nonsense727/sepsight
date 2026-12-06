"""Isotonic calibration of an ensemble's risk, fitted on A out-of-fold scores only.

Ranking (AUROC/AUPRC) is unchanged by a monotone map; this makes the risk value interpretable as a
probability. Reports Brier score, mean prediction vs observed rate and 10-bin expected calibration
error (equal-count bins) on the chosen B half, before and after calibration, and saves the map.

Usage: python -I scripts/calibrate.py <dev|test> <out_dir> model[+model...]
"""
import importlib.util
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import brier_score_loss

_s = importlib.util.spec_from_file_location("es", Path(__file__).with_name("eval_suite.py"))
es = importlib.util.module_from_spec(_s)
_s.loader.exec_module(es)


def ece(y, p, bins=10):
    o = np.argsort(p, kind="stable")
    parts = np.array_split(o, bins)
    return float(sum(len(ix) * abs(p[ix].mean() - y[ix].mean()) for ix in parts) / len(p)), \
        [(round(float(p[ix].mean()), 4), round(float(y[ix].mean()), 4)) for ix in parts]


def report(y, p):
    e, table = ece(y, p)
    return {"brier": round(float(brier_score_loss(y, p)), 5), "mean_pred": round(float(p.mean()), 4),
            "observed": round(float(y.mean()), 4), "ECE_10bin": round(e, 4), "bins(mean_pred,observed)": table}


def main(which, out, models):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    ms = models.split("+")
    A = es.combined(ms, "oof_A.parquet")
    B = es.combined(ms, "predictions_B.parquet")
    odd = B.patient_id.str[1:].astype(int) % 2 == 1
    S = B[odd if which == "test" else ~odd]
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(A.risk, A.SepsisLabel)
    y, p = S.SepsisLabel.to_numpy(), S.risk.to_numpy()
    res = {"models": ms, "subset": f"B-{which}", "raw": report(y, p), "isotonic_from_A": report(y, iso.predict(p))}
    (out / f"calibration_{which}.json").write_text(json.dumps(res, indent=2))
    pickle.dump(iso, open(out / "isotonic_A.pkl", "wb"))
    for k in ["raw", "isotonic_from_A"]:
        print(k, {kk: v for kk, v in res[k].items() if kk != "bins(mean_pred,observed)"})


if __name__ == "__main__":
    main(*sys.argv[1:4])
