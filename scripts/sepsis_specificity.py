"""Does the model predict sepsis, or just 'a sick patient'? Three checks on hospital-B test patients.

1. Within equal severity: AUROC of the risk score inside NEWS2 strata (0-2, 3-4, 5-6, >=7). A model that
   only tracks how sick someone is would be near 0.5 inside a stratum.
2. Added value over NEWS2: logistic regression label ~ NEWS2 vs label ~ NEWS2 + logit(risk) (fit on B-dev,
   scored on B-test), and the risk's odds ratio adjusted for NEWS2.
3. What the score leans on: mean |SHAP| by feature group (vital-sign physiology, labs, measurement process
   = was it measured / how long ago / how often, demographics & admission).
NEWS2 is the partial version (no AVPU / O2 in PhysioNet). Deployed model: Cap48 boosters, ICULOS fixed 24.
Usage: python -I scripts/sepsis_specificity.py  ->  results/sepsis_specificity.json
"""
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
DIRS = ["model_cap48_t103", "model_cap48_t102"]


def group(name):
    if any(s in name for s in ("_hours_since", "_measured", "_count")):
        return "measurement process (measured? how long ago? how often?)"
    if name.split("_")[0] in ("Lactate", "WBC", "Creatinine", "Platelets", "Bilirubin"):
        return "labs (values, changes)"
    if name in ("Age", "Gender", "HospAdmTime", "ICULOS"):
        return "demographics / admission"
    return "vital signs (values, trends, variability)"


def main():
    bs = [lgb.Booster(model_file=str(ROOT / f"results/{d}/lgbm_v0.txt")) for d in DIRS]
    names = bs[0].feature_name()
    f = pd.read_parquet(ROOT / "data/features_v1_cap48.parquet", columns=["patient_id", "hour", "SepsisLabel", "set", *names],
                        filters=[("set", "==", "B")]).sort_values(["patient_id", "hour"]).reset_index(drop=True)
    X = f[names].astype("float32")
    X["ICULOS"] = np.float32(24)
    f["risk"] = np.mean([b.predict(X, num_threads=2) for b in bs], axis=0)
    news = pd.read_parquet(ROOT / "results/model_base_NEWS2/predictions_B.parquet")[["patient_id", "hour", "risk"]].rename(columns={"risk": "news2"})
    f = f.merge(news, on=["patient_id", "hour"])
    test = f.patient_id.str[1:].astype(int) % 2 == 1
    out = {}
    # 1. within NEWS2 strata
    d = f[test]
    strata = {}
    for name, lo, hi in [("NEWS2 0-2", 0, 2), ("NEWS2 3-4", 3, 4), ("NEWS2 5-6", 5, 6), ("NEWS2 >=7", 7, 99)]:
        s = d[(d.news2 >= lo) & (d.news2 <= hi)]
        strata[name] = {"hours": int(len(s)), "sepsis_label_share_pct": round(100 * float(s.SepsisLabel.mean()), 2),
                        "AUROC_risk_inside": round(roc_auc_score(s.SepsisLabel, s.risk), 3)}
    out["1_within_NEWS2_strata"] = strata
    out["1_overall"] = {"AUROC_risk": round(roc_auc_score(d.SepsisLabel, d.risk), 3), "AUROC_NEWS2": round(roc_auc_score(d.SepsisLabel, d.news2), 3)}
    # 2. added value over NEWS2
    lg = lambda p: np.log(np.clip(p, 1e-4, 1 - 1e-4) / (1 - np.clip(p, 1e-4, 1 - 1e-4)))
    dev = f[~test]
    m1 = LogisticRegression(max_iter=1000).fit(dev[["news2"]], dev.SepsisLabel)
    Xd = np.c_[dev.news2, lg(dev.risk)]
    Xt = np.c_[d.news2, lg(d.risk)]
    sd = Xd.std(axis=0)
    m2 = LogisticRegression(max_iter=1000).fit(Xd / sd, dev.SepsisLabel)
    out["2_added_value"] = {
        "AUROC_NEWS2_only": round(roc_auc_score(d.SepsisLabel, m1.predict_proba(d[["news2"]])[:, 1]), 3),
        "AUROC_NEWS2_plus_risk": round(roc_auc_score(d.SepsisLabel, m2.predict_proba(Xt / sd)[:, 1]), 3),
        "OR_per_1SD_risk_adjusted_for_NEWS2": round(float(np.exp(m2.coef_[0][1])), 2),
        "OR_per_1SD_NEWS2_adjusted_for_risk": round(float(np.exp(m2.coef_[0][0])), 2)}
    # 3. SHAP by group on a sample of test hours (all septic hours + an equal-size random sample of the rest)
    pos = d[d.SepsisLabel == 1]
    neg = d[d.SepsisLabel == 0].sample(min(len(d) - len(pos), 20000), random_state=7)
    smp = pd.concat([pos, neg])
    Xs = smp[names].astype("float32")
    Xs["ICULOS"] = np.float32(24)
    c = np.mean([b.predict(Xs, pred_contrib=True, num_threads=2)[:, :-1] for b in bs], axis=0)
    imp = pd.Series(np.abs(c).mean(axis=0), index=names)
    grp = imp.groupby(imp.index.map(group)).sum()
    out["3_shap_share_pct"] = (100 * grp / grp.sum()).round(1).sort_values(ascending=False).to_dict()
    out["3_top15_features"] = (100 * imp / imp.sum()).round(1).sort_values(ascending=False).head(15).to_dict()
    (ROOT / "results/sepsis_specificity.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
