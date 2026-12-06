"""Adversarial validation: which features tell hospital A from hospital B?

Trains LightGBM to predict the hospital (A=0, B=1) from features only; B labels are never used.
Features with high gain here are hospital-specific (charting practice, units, ordering habits)
and are candidates to drop for better cross-hospital transfer.

Usage: python -I scripts/adv_validation.py <features_parquet> <out_csv>
"""
import sys

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold

ID_COLS = ["patient_id", "set", "hour", "SepsisLabel"]


def main(path: str, out: str) -> None:
    df = pd.read_parquet(path)
    rng = np.random.default_rng(0)
    pats = df.patient_id.unique()
    keep = set(rng.choice(pats, size=12000, replace=False))
    d = df[df.patient_id.isin(keep)].reset_index(drop=True)
    del df
    feats = [c for c in d.columns if c not in ID_COLS]
    X, y = d[feats].to_numpy(np.float32), (d.set == "B").to_numpy().astype(int)
    p = dict(objective="binary", learning_rate=0.1, num_leaves=31, min_data_in_leaf=200,
             feature_fraction=0.8, verbose=-1, num_threads=4, seed=0)
    oof, imp = np.zeros(len(d)), np.zeros(len(feats))
    for tr, va in GroupKFold(3).split(X, groups=d.patient_id):
        m = lgb.train(p, lgb.Dataset(X[tr], y[tr], feature_name=feats), 200)
        oof[va] = m.predict(X[va])
        imp += m.feature_importance("gain")
    print(f"hospital classifier AUROC (0.5 = indistinguishable): {roc_auc_score(y, oof):.4f}")
    s = pd.Series(imp / imp.sum() * 100, index=feats).sort_values(ascending=False).round(2)
    s.to_csv(out, header=["gain_pct"])
    print(s.head(25).to_string())


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
