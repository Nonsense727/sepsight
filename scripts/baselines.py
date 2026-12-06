"""Baselines saved in the same format as the LightGBM runs (oof_A.parquet, predictions_B.parquet),
so every model goes through the same evaluation.

Rule scores (no training; computed on forward-filled values from features_v2.parquet):
  SIRS (HR>90, Resp>20, Temp>38 or <36, WBC>12 or <4), qSOFA partial (Resp>=22, SBP<=100),
  NEWS2 partial (no consciousness / supplemental O2).
Logistic Regression on the v1 feature set: missing values -> training-fold medians, plus
standardisation, both fitted inside each training fold only (no leakage). Class weight balanced.

Usage: python -I scripts/baselines.py <features_v2.parquet> <features_v1.parquet>
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ID = ["patient_id", "set", "hour", "SepsisLabel"]


def save(name, A, B, a_score, b_score):
    out = Path(f"results/model_{name}")
    out.mkdir(parents=True, exist_ok=True)
    for df, s, f in [(A, a_score, "oof_A.parquet"), (B, b_score, "predictions_B.parquet")]:
        pd.DataFrame({"patient_id": df.patient_id, "hour": df.hour, "SepsisLabel": df.SepsisLabel,
                      "risk": np.asarray(s, dtype="float32")}).to_parquet(out / f, index=False)
    print(f"saved {out}", flush=True)


def main(v2_path, v1_path):
    rules = pd.read_parquet(v2_path, columns=ID + ["SIRS", "qSOFA_p", "NEWS_p"])
    A, B = rules[rules.set == "A"].reset_index(drop=True), rules[rules.set == "B"].reset_index(drop=True)
    # tiny jitter-free tie-breaker is not needed: ties are handled by threshold search on integers
    for col, name in [("SIRS", "base_SIRS"), ("qSOFA_p", "base_qSOFA"), ("NEWS_p", "base_NEWS2")]:
        save(name, A, B, A[col].fillna(0), B[col].fillna(0))
    del rules, A, B

    df = pd.read_parquet(v1_path)
    feats = [c for c in df.columns if c not in ID]
    A, B = df[df.set == "A"].reset_index(drop=True), df[df.set == "B"].reset_index(drop=True)
    del df
    XA, yA = A[feats].to_numpy(np.float32), A.SepsisLabel.to_numpy()
    XB = B[feats].to_numpy(np.float32)

    def model():
        return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                             LogisticRegression(class_weight="balanced", max_iter=300, C=0.1))

    oof = np.zeros(len(A))
    for k, (tr, va) in enumerate(GroupKFold(5).split(XA, groups=A.patient_id)):
        m = model().fit(XA[tr], yA[tr])
        oof[va] = m.predict_proba(XA[va])[:, 1]
        print(f"LR fold {k} done", flush=True)
    final = model().fit(XA, yA)
    save("base_LR", A, B, oof, final.predict_proba(XB)[:, 1])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
