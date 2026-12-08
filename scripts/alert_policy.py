"""Choose the alert policy (A) for the model with ICULOS fixed at 24 h (C), without retraining.

C: the final boosters (LightGBM x2, Cap48) are scored with ICULOS = 24 for every hour, so the
   score no longer uses time-in-unit (the dataset artifact: non-septic records stop near 60 h).
A: an alert fires at hour h when risk >= t for k consecutive scored hours and, optionally, the
   hour's NEWS2 (partial: no AVPU / O2 in PhysioNet) is >= g.
Two threshold choices, both made on B-dev (even ids), reported once on B-test (odd ids). Clean hours = rows with ICULOS <= 60, and septic
patients only if onset falls inside those rows (later onsets are where the artifact lives):
  f1       best patient-level F1 (alert before onset = TP, any alert in a non-septic patient = FP)
  matched  the same share of falsely alerted non-septic patients as the old Cap48 model at 0.0982
           (same nurse workload) -> deployed, because missing sepsis costs more than a false alarm
Onset = first SepsisLabel hour + 6 (PhysioNet labels start 6 h early).

Usage: python -I scripts/alert_policy.py  ->  results/alert_policy.json
"""
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
DEP = ["model_cap48_t103", "model_cap48_t102"]
FIX = 24.0
REFRACTORY = 12


def load():
    f = pd.read_parquet(ROOT / "data/features_v1_cap48.parquet", filters=[("set", "==", "B")])
    f = f.sort_values(["patient_id", "hour"]).reset_index(drop=True)
    bs = [lgb.Booster(model_file=str(ROOT / f"results/{d}/lgbm_v0.txt")) for d in DEP]
    X = f[bs[0].feature_name()].astype("float32")
    X["ICULOS"] = np.float32(FIX)
    df = f[["patient_id", "hour", "SepsisLabel"]].copy()
    df["risk"] = np.mean([b.predict(X, num_threads=2) for b in bs], axis=0)
    del f, X
    old = [pd.read_parquet(ROOT / f"results/{d}/predictions_B.parquet") for d in DEP]
    o = old[0][["patient_id", "hour"]].copy()
    o["risk_old"] = (old[0].risk.to_numpy() + old[1].risk.to_numpy()) / 2
    news = pd.read_parquet(ROOT / "results/model_base_NEWS2/predictions_B.parquet").rename(columns={"risk": "news2"})
    raw = pd.read_parquet(ROOT / "data/physionet2019.parquet", columns=["patient_id", "hour", "ICULOS"], filters=[("set", "==", "B")])
    df = df.merge(o, on=["patient_id", "hour"]).merge(news[["patient_id", "hour", "news2"]], on=["patient_id", "hour"]).merge(raw, on=["patient_id", "hour"])
    df["test"] = df.patient_id.str[1:].astype(int) % 2 == 1
    on = df[df.SepsisLabel == 1].groupby("patient_id").hour.min() + 6
    df["onset"] = df.patient_id.map(on)
    return df


def fire(df, col, t, k, g):
    hit = (df[col] >= t) & (df.news2 >= g)
    if k > 1:   # k consecutive scored hours at/above t (same patient)
        run = hit.astype(int).groupby(df.patient_id).rolling(k, min_periods=k).sum().reset_index(level=0, drop=True)
        hit = run.sort_index() >= k
    return hit.to_numpy()


def episodes(pid, hour, alert):
    """alert starts with a 12 h refractory period (what the gateway shows the nurse)"""
    n, last_p, last_h = 0, None, -1e9
    for p, h, a in zip(pid, hour, alert):
        if p != last_p:
            last_p, last_h = p, -1e9
        if a and h - last_h >= REFRACTORY:
            n += 1
            last_h = h
    return n


def score(df, alert):
    d = df.assign(a=alert)
    sep, non = d[d.onset.notna()], d[d.onset.isna()]
    early = sep[sep.a & (sep.hour <= sep.onset)].groupby("patient_id").hour.min()
    lead = d.drop_duplicates("patient_id").set_index("patient_id").onset[early.index] - early
    win12 = sep[sep.a & (sep.hour <= sep.onset) & (sep.hour >= sep.onset - 12)].patient_id.nunique()
    n_sep, n_non = sep.patient_id.nunique(), non.patient_id.nunique()
    tp, fp = early.size, non[non.a].patient_id.nunique()
    sens, ppv = tp / n_sep, tp / max(1, tp + fp)
    ep = episodes(non.patient_id.to_numpy(), non.hour.to_numpy(), non.a.to_numpy())
    return {"septic": int(n_sep), "TP": int(tp), "FN": int(n_sep - tp), "nonseptic": int(n_non), "FP": int(fp), "TN": int(n_non - fp),
            "sensitivity": round(sens, 4), "specificity": round(1 - fp / n_non, 4), "PPV": round(ppv, 4),
            "F1": round(2 * ppv * sens / max(1e-9, ppv + sens), 4), "alert_in_12h_before_onset": round(win12 / n_sep, 4),
            "median_lead_h": float(lead.median()) if tp else None,
            "false_alerts_per_nonseptic_patient_day": round(ep / (len(non) / 24), 4)}


def auc(d, col):
    return {"AUROC": round(roc_auc_score(d.SepsisLabel, d[col]), 4), "AUPRC": round(average_precision_score(d.SepsisLabel, d[col]), 4)}


def main():
    df = load()
    dev, test = df[~df.test].reset_index(drop=True), df[df.test].reset_index(drop=True)
    neg = dev[dev.onset.isna()].risk
    grid = []
    for q in [0.90, 0.93, 0.95, 0.96, 0.97, 0.975, 0.98, 0.985, 0.99, 0.993, 0.995]:
        t = float(neg.quantile(q))
        for k in [1, 2, 3]:
            for g in [0, 3, 5]:
                s = score(dev, fire(dev, "risk", t, k, g))
                grid.append({"t": round(t, 4), "k": k, "g": g, **s})
    best = max(grid, key=lambda r: r["F1"])
    # matched: same fraction of non-septic B-dev patients with any alert as the old model at 0.0982
    nonp = dev[dev.onset.isna()]
    frac = (nonp.groupby("patient_id").risk_old.max() >= 0.0982).mean()
    t_m = float(nonp.groupby("patient_id").risk.max().quantile(1 - frac))
    t, k, g = round(t_m, 4), 1, 0
    out = {"policy": {"iculos_fixed_h": FIX, "threshold": t, "consecutive_hours": k, "news2_min": g, "rule": "matched"},
           "matched_on_B_dev": {"old_fp_patient_share": round(float(frac), 4), **score(dev, fire(dev, "risk", t, 1, 0))},
           "f1_on_B_dev": best, "B_dev_grid_top10": sorted(grid, key=lambda r: -r["F1"])[:10]}
    clean = test[test.ICULOS <= 60]
    last = clean.groupby("patient_id").hour.transform("max")
    clean = clean[clean.onset.isna() | (clean.onset <= last)].reset_index(drop=True)   # septic: onset inside clean rows
    for name, d in [("all_hours", test), ("clean_hours_ICULOS_le60", clean)]:
        out[name] = {
            "old_deployed_cap48_thr0.0982": {**auc(d, "risk_old"), **score(d, fire(d, "risk_old", 0.0982, 1, 0))},
            "new_matched": {**auc(d, "risk"), **score(d, fire(d, "risk", t, k, g))},
            "new_f1": score(d, fire(d, "risk", best["t"], best["k"], best["g"])),
        }
    (ROOT / "results/alert_policy.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(json.dumps({k: v for k, v in out.items() if k != "B_dev_grid_top10"}, indent=1, ensure_ascii=False))
    print("top grid:", [(r["t"], r["k"], r["g"], r["F1"], r["sensitivity"], r["PPV"]) for r in out["B_dev_grid_top10"]])


if __name__ == "__main__":
    main()
