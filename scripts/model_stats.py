"""Confusion-matrix statistics of the deployed model on B-test, and how much it leans on ICULOS.

B-test = hospital-B patients with odd numeric id (never used for model choice). Threshold 0.0982
(chosen on hospital A). "Clean hours" = ICULOS <= 60 (non-septic records stop near 60 h, so longer
stays are almost all septic: an artifact of the dataset, not of real patients).

Compared on the same rows:
  deployed   LightGBM x2 Cap48 (ICULOS clipped at 48)
  frozen     the same boosters with ICULOS replaced by a constant 24 h (no retraining): how much of
             the score comes from ICULOS
  noicu      LightGBM x2 trained without ICULOS (earlier experiment v1noicu t5+t16); its threshold is
             set to give the same hourly false-positive rate as `deployed` on B-test (comparison only)

Usage: python -I scripts/model_stats.py  ->  results/model_stats.json
"""
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
THR = 0.0982
DEP = ["model_cap48_t103", "model_cap48_t102"]
NOICU = ["model_v1noicu_t5", "model_v1noicu_t16"]


def preds(dirs):
    ps = [pd.read_parquet(ROOT / f"results/{d}/predictions_B.parquet").sort_values(["patient_id", "hour"]).reset_index(drop=True) for d in dirs]
    out = ps[0][["patient_id", "hour", "SepsisLabel"]].copy()
    out["risk"] = np.mean([p.risk.to_numpy() for p in ps], axis=0)
    return out


def hourly(y, r, thr):
    p = r >= thr
    tp, fp = int((p & (y == 1)).sum()), int((p & (y == 0)).sum())
    fn, tn = int((~p & (y == 1)).sum()), int((~p & (y == 0)).sum())
    return {"TP": tp, "FP": fp, "FN": fn, "TN": tn,
            "sensitivity": round(tp / (tp + fn), 4), "specificity": round(tn / (tn + fp), 4),
            "PPV": round(tp / max(1, tp + fp), 4), "NPV": round(tn / max(1, tn + fn), 4),
            "F1": round(2 * tp / max(1, 2 * tp + fp + fn), 4), "accuracy": round((tp + tn) / len(y), 4),
            "AUROC": round(roc_auc_score(y, r), 4), "AUPRC": round(average_precision_score(y, r), 4),
            "prevalence": round(float(y.mean()), 4)}


def patients(df, thr):
    """Septic patient: early TP if any alert at or before onset (first label hour + 6)."""
    g = df.assign(alert=df.risk >= thr)
    onset = g[g.SepsisLabel == 1].groupby("patient_id").hour.min() + 6
    g["onset"] = g.patient_id.map(onset)
    sep = g[g.onset.notna()]
    non = g[g.onset.isna()]
    early = sep[sep.alert & (sep.hour <= sep.onset)].groupby("patient_id").hour.min()
    lead = (onset[early.index] - early)
    n_sep, n_non = int(onset.size), int(non.patient_id.nunique())
    tp = int(early.size)
    fp = int(non[non.alert].patient_id.nunique())
    days = len(non) / 24
    return {"septic_patients": n_sep, "TP_alert_before_onset": tp, "FN_no_alert_before_onset": n_sep - tp,
            "nonseptic_patients": n_non, "FP_patients_any_alert": fp, "TN_patients_no_alert": n_non - fp,
            "patient_sensitivity": round(tp / n_sep, 4), "patient_specificity": round(1 - fp / n_non, 4),
            "patient_PPV": round(tp / max(1, tp + fp), 4),
            "median_lead_h": float(lead.median()) if tp else None,
            "alert_hours_per_nonseptic_patient_day": round(float(non.alert.sum()) / days, 3)}


def main():
    raw = pd.read_parquet(ROOT / "data/physionet2019.parquet", columns=["patient_id", "hour", "ICULOS"],
                          filters=[("set", "==", "B")])
    dep = preds(DEP).merge(raw, on=["patient_id", "hour"], how="left")
    test = dep.patient_id.str[1:].astype(int) % 2 == 1
    dep = dep[test].reset_index(drop=True)

    # same boosters, ICULOS frozen at 24 h
    feats = pd.read_parquet(ROOT / "data/features_v1_cap48.parquet", filters=[("set", "==", "B")])
    feats = feats[feats.patient_id.str[1:].astype(int) % 2 == 1].sort_values(["patient_id", "hour"]).reset_index(drop=True)
    bs = [lgb.Booster(model_file=str(ROOT / f"results/{d}/lgbm_v0.txt")) for d in DEP]
    X = feats[bs[0].feature_name()].astype("float32")
    X["ICULOS"] = np.float32(24)
    froz = feats[["patient_id", "hour"]].copy()
    froz["risk_frozen"] = np.mean([b.predict(X, num_threads=2) for b in bs], axis=0)
    del feats, X
    dep = dep.merge(froz, on=["patient_id", "hour"], how="left")
    noi = preds(NOICU).rename(columns={"risk": "risk_noicu"}).drop(columns="SepsisLabel")
    dep = dep.merge(noi, on=["patient_id", "hour"], how="left")

    out = {"threshold": THR, "rows": int(len(dep)), "patients": int(dep.patient_id.nunique())}
    fpr = None
    for name, mask in [("all_hours", np.ones(len(dep), bool)), ("clean_hours_ICULOS_le60", (dep.ICULOS <= 60).to_numpy())]:
        d = dep[mask]
        y = d.SepsisLabel.to_numpy()
        res = {"deployed": hourly(y, d.risk.to_numpy(), THR)}
        if fpr is None:
            fpr = 1 - res["deployed"]["specificity"]
            thr_noicu = float(np.quantile(d.risk_noicu[y == 0], 1 - fpr))
            thr_froz = float(np.quantile(d.risk_frozen[y == 0], 1 - fpr))
            out["noicu_threshold_same_FPR"] = round(thr_noicu, 4)
            out["frozen_threshold_same_FPR"] = round(thr_froz, 4)
        res["frozen_ICULOS_24"] = hourly(y, d.risk_frozen.to_numpy(), thr_froz)
        res["noicu_model"] = hourly(y, d.risk_noicu.to_numpy(), thr_noicu)
        res["patients_deployed"] = patients(d, THR)
        res["patients_noicu"] = patients(d.assign(risk=d.risk_noicu), thr_noicu)
        out[name] = res
    (ROOT / "results/model_stats.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
