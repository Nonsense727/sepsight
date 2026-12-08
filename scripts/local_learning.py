"""Learning from local patients: does the A-trained model get better as a new hospital's patients arrive?

Simulation of the planned "learner" in the gateway, without leakage:
  local stream  = hospital-B dev patients (even ids), arriving in a random order (seed 7);
                  a patient's label is known once he/she is discharged
  future        = hospital-B test patients (odd ids): never used for training or thresholds
For N = 0, 100, 300, 1000, 3000, all local patients:
  base        the deployed model (LightGBM x2 Cap48 trained on A, ICULOS fixed at 24)
  threshold   base model; threshold re-chosen on the N local patients so that 9% of non-septic
              patients get an alert (the target workload). Checks that the threshold tracks.
  warm        base boosters + extra trees trained only on the N local patients (LightGBM
              init_model), early stopping on 20% of them. Cheap: runs on a weak server.
  retrain     one booster trained from scratch on A + N local patients (reference, N >= 1000)
Reported on the future patients: AUROC / AUPRC (all hours, clean hours ICULOS <= 60) and the
number of septic patients alerted before onset when 9% of non-septic patients are alerted.

Usage: python -I scripts/local_learning.py  ->  results/local_learning.json
"""
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
DIRS = ["model_cap48_t103", "model_cap48_t102"]
FIX = np.float32(24)
FP_SHARE = 0.0902          # share of non-septic patients alerted by the deployed model (B-dev)
STEPS = [100, 300, 1000, 3000, None]
RETRAIN_AT = {1000, 3000, None}


def onset_of(df):
    on = df[df.SepsisLabel == 1].groupby("patient_id").hour.min() + 6
    return df.patient_id.map(on)


def patient_curve(d, risk):
    """max risk before onset (septic) and anywhere (non-septic), per patient"""
    x = d.assign(r=risk)
    sep = x.onset.notna()
    pre = x[sep & (x.hour <= x.onset)].groupby("patient_id").r.max()
    non = x[~sep].groupby("patient_id").r.max()
    return pre, non, int(x[sep].patient_id.nunique())


def at_share(d, risk, share=FP_SHARE):
    pre, non, ns = patient_curve(d, risk)
    t = float(non.quantile(1 - share))
    tp = int((pre >= t).sum())
    fp = int((non >= t).sum())
    return {"TP": tp, "septic": ns, "FP": fp, "sens": round(tp / ns, 4), "PPV": round(tp / max(1, tp + fp), 4)}


def evaluate(fut, clean_mask, risk):
    c = fut[clean_mask]
    rc = risk[clean_mask]
    return {"AUROC": round(roc_auc_score(fut.SepsisLabel, risk), 4), "AUPRC": round(average_precision_score(fut.SepsisLabel, risk), 4),
            "AUROC_clean": round(roc_auc_score(c.SepsisLabel, rc), 4), "AUPRC_clean": round(average_precision_score(c.SepsisLabel, rc), 4),
            "at_9pct_FP_all": at_share(fut, risk), "at_9pct_FP_clean": at_share(c, rc)}


def main():
    names = lgb.Booster(model_file=str(ROOT / f"results/{DIRS[0]}/lgbm_v0.txt")).feature_name()
    cols = ["patient_id", "hour", "SepsisLabel", "set", *[n for n in names if n not in ("patient_id",)]]
    feats = pd.read_parquet(ROOT / "data/features_v1_cap48.parquet", columns=list(dict.fromkeys(cols)))
    feats[names] = feats[names].astype("float32")
    feats["ICULOS"] = FIX
    A = feats[feats.set == "A"]
    B = feats[feats.set == "B"].sort_values(["patient_id", "hour"]).reset_index(drop=True)
    del feats
    raw = pd.read_parquet(ROOT / "data/physionet2019.parquet", columns=["patient_id", "hour", "ICULOS"],
                          filters=[("set", "==", "B")]).rename(columns={"ICULOS": "ICULOS_raw"})
    B = B.merge(raw, on=["patient_id", "hour"], how="left")      # features file holds ICULOS already capped at 48
    B["onset"] = onset_of(B)
    odd = B.patient_id.str[1:].astype(int) % 2 == 1
    fut, loc = B[odd].reset_index(drop=True), B[~odd].reset_index(drop=True)
    clean_idx = fut.index[(fut.ICULOS_raw <= 60)]
    clean = pd.Series(False, index=fut.index)
    clean[clean_idx] = True
    ok = fut.onset.isna() | (fut.onset <= fut.patient_id.map(fut[fut.ICULOS_raw <= 60].groupby("patient_id").hour.max()))
    clean = (clean & ok).to_numpy()            # septic patients only if onset falls inside clean rows
    Xf = fut[names]
    base = [lgb.Booster(model_file=str(ROOT / f"results/{d}/lgbm_v0.txt")) for d in DIRS]
    pred = lambda bs, X: np.mean([b.predict(X, num_threads=2) for b in bs], axis=0)
    r_base = pred(base, Xf)
    order = np.random.default_rng(7).permutation(loc.patient_id.unique())
    out = {"future_patients": int(fut.patient_id.nunique()), "future_hours": int(len(fut)),
           "local_patients_total": int(len(order)), "steps": []}
    row0 = {"N": 0, "base": evaluate(fut, clean, r_base)}
    out["steps"].append(row0)
    print(json.dumps(row0))
    params = dict(objective="binary", learning_rate=0.03, num_leaves=31, max_depth=6, feature_fraction=0.3,
                  bagging_fraction=0.6, bagging_freq=1, lambda_l2=5.0, scale_pos_weight=1.6, num_threads=2,
                  verbose=-1, seed=7)
    for n in STEPS:
        ids = order if n is None else order[:n]
        L = loc[loc.patient_id.isin(set(ids))]
        row = {"N": int(len(ids)), "local_septic": int(L.groupby("patient_id").SepsisLabel.max().sum())}
        # threshold-only: base model, threshold from local non-septic patients
        r_loc = pred(base, L[names])
        _, non_loc, _ = patient_curve(L, r_loc)
        t = float(non_loc.quantile(1 - FP_SHARE))
        pre, non, ns = patient_curve(fut, r_base)
        row["threshold"] = {"t": round(t, 4), "future_FP_share": round(float((non >= t).mean()), 4),
                            "future_TP": int((pre >= t).sum()), "septic": ns}
        # warm start: extra trees on local patients only
        rng = np.random.default_rng(11)
        hold = set(rng.choice(ids, size=max(1, len(ids) // 5), replace=False))
        tr, va = L[~L.patient_id.isin(hold)], L[L.patient_id.isin(hold)]
        p = dict(params, min_data_in_leaf=int(max(20, min(421, len(tr) / 200))))
        warm, rounds = [], []
        for b in base:
            dtr = lgb.Dataset(tr[names], tr.SepsisLabel, free_raw_data=False)
            dva = lgb.Dataset(va[names], va.SepsisLabel, reference=dtr)
            w = lgb.train(p, dtr, num_boost_round=300, init_model=b, valid_sets=[dva],
                          callbacks=[lgb.early_stopping(20, verbose=False)])
            rounds.append(w.best_iteration - b.num_trees() if w.best_iteration else 0)
            warm.append(w)
        r_warm = np.mean([w.predict(Xf, num_iteration=w.best_iteration or None, num_threads=2) for w in warm], axis=0)
        row["warm"] = {"extra_trees": rounds, **evaluate(fut, clean, r_warm)}
        # full retrain on A + local (reference, one booster with the deployed booster's settings)
        if n in RETRAIN_AT:
            AL = pd.concat([A, L])
            pos = AL.SepsisLabel.mean()
            p2 = dict(objective="binary", learning_rate=0.05, num_leaves=199, max_depth=8, min_data_in_leaf=421,
                      feature_fraction=0.3, bagging_fraction=0.54, bagging_freq=1, lambda_l1=0.108, lambda_l2=4.99,
                      scale_pos_weight=1.6224, num_threads=2, verbose=-1, seed=7)
            m = lgb.train(p2, lgb.Dataset(AL[names], AL.SepsisLabel), num_boost_round=103)
            row["retrain_A_plus_local"] = evaluate(fut, clean, m.predict(Xf, num_threads=2))
            del AL
        out["steps"].append(row)
        print(json.dumps(row))
        (ROOT / "results/local_learning.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
