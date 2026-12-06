"""Local-adaptation experiment: how much does a little data from the target hospital help?

B-dev (even ids of hospital B) is split by patient into a "local pool" (half) and an evaluation half.
Train on A + k patients from the local pool (k = 0, 250, 500, 1000, 2500, 5000), evaluate on the
evaluation half (all hours and clean hours, ICULOS <= 60). B-test (odd ids) is never touched.
Fixed number of boosting rounds (mean best iteration of the tuned model's CV) so no threshold or
early stopping on the evaluation half is needed; metrics are threshold-free (AUROC, AUPRC).
Each k is repeated with 2 different patient draws and averaged.

Usage: python -I scripts/adapt_experiment.py <features_parquet> <params_json> <metrics_json_of_tuned_model> <out_csv>
"""
import json
import sys

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

ID = ["patient_id", "set", "hour", "SepsisLabel"]
KS = [0, 250, 500, 1000, 2500, 5000]


def main(feat, params_path, metrics_path, out_csv):
    df = pd.read_parquet(feat)
    raw = pd.read_parquet("data/physionet2019.parquet", columns=["patient_id", "hour", "ICULOS"]).rename(columns={"ICULOS": "ICU_raw"})
    df = df.merge(raw, on=["patient_id", "hour"], how="left")
    feats = [c for c in df.columns if c not in ID + ["ICU_raw"]]
    A = df[df.set == "A"]
    Bdev = df[(df.set == "B") & (df.patient_id.str[1:].astype(int) % 2 == 0)]
    pids = np.array(sorted(Bdev.patient_id.unique()))
    rng = np.random.default_rng(0)
    rng.shuffle(pids)
    pool, evalp = pids[: len(pids) // 2], set(pids[len(pids) // 2:])
    E = Bdev[Bdev.patient_id.isin(evalp)]
    clean = E.ICU_raw.to_numpy() <= 60
    XE, yE = E[feats].to_numpy(np.float32), E.SepsisLabel.to_numpy()
    params = json.load(open(params_path))
    params.update(objective="binary", learning_rate=0.05, verbose=-1, seed=42, bagging_freq=1)
    rounds = int(np.mean(json.load(open(metrics_path))["cv_A"]["best_iterations"]))
    XA, yA = A[feats].to_numpy(np.float32), A.SepsisLabel.to_numpy()
    rows = []
    for k in KS:
        for rep in ([0] if k == 0 else [1, 2]):
            if k:
                sel = np.random.default_rng(rep).choice(pool, size=k, replace=False)
                L = Bdev[Bdev.patient_id.isin(set(sel))]
                X = np.vstack([XA, L[feats].to_numpy(np.float32)])
                y = np.r_[yA, L.SepsisLabel.to_numpy()]
            else:
                X, y = XA, yA
            m = lgb.train(params, lgb.Dataset(X, y), rounds)
            p = m.predict(XE)
            r = {"local_patients": k, "rep": rep,
                 "AUROC_all": roc_auc_score(yE, p), "AUPRC_all": average_precision_score(yE, p),
                 "AUROC_clean": roc_auc_score(yE[clean], p[clean]), "AUPRC_clean": average_precision_score(yE[clean], p[clean])}
            rows.append(r)
            print({k2: (round(v, 4) if isinstance(v, float) else v) for k2, v in r.items()}, flush=True)
    out = pd.DataFrame(rows)
    out.to_csv(out_csv, index=False)
    print(out.groupby("local_patients")[["AUROC_all", "AUPRC_all", "AUROC_clean", "AUPRC_clean"]].mean().round(4).to_string())


if __name__ == "__main__":
    main(*sys.argv[1:5])
