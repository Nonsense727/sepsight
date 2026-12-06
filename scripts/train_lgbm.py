"""Train LightGBM on PhysioNet 2019 set A, evaluate on set B, and compare with qSOFA/NEWS2-style baselines.

- 5-fold patient-grouped CV on A gives out-of-fold scores; the alert threshold is the one that
  maximises the official normalised utility on those A scores, then it is frozen and applied to B.
- Utility follows the official PhysioNet 2019 evaluate_sepsis_score.py (dt_early=-12,
  dt_optimal=-6, dt_late=3, max_u_tp=1, min_u_fn=-2, u_fp=-0.05, u_tn=0).

Usage: python -I scripts/train_lgbm.py <features_parquet> <out_dir> [comma-separated columns to drop]
"""
import json
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupKFold

ID_COLS = ["patient_id", "set", "hour", "SepsisLabel"]
PARAMS = dict(objective="binary", learning_rate=0.05, num_leaves=63, min_data_in_leaf=200,
              feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, lambda_l2=1.0,
              metric="average_precision", num_threads=4, verbose=-1, seed=42)

import os
# Optional overrides via environment (keeps CLI backwards compatible):
#   LGB_PARAMS='{"num_leaves":127}'  -> merged into PARAMS
#   LGB_WEIGHTED=1                   -> utility-shaped sample weights (see sample_weights)
EXTRA_PARAMS = json.loads(os.environ.get("LGB_PARAMS", "{}"))
WEIGHTED = os.environ.get("LGB_WEIGHTED") == "1"
#   LGB_CURATE=1  -> training-only curation of A (teammate's approach): drop patients whose first row is
#                    already positive, and drop rows after the onset proxy (hour > first label + 6).
#                    B is never curated.
CURATE = os.environ.get("LGB_CURATE") == "1"

DT_EARLY, DT_OPT, DT_LATE = -12, -6, 3
M1, B1 = 1 / (DT_OPT - DT_EARLY), -(1 / (DT_OPT - DT_EARLY)) * DT_EARLY
M2, B2 = -1 / (DT_LATE - DT_OPT), (1 / (DT_LATE - DT_OPT)) * DT_LATE
M3, B3 = -2 / (DT_LATE - DT_OPT), (2 / (DT_LATE - DT_OPT)) * DT_OPT


def t_sepsis_per_row(df: pd.DataFrame) -> np.ndarray:
    first = df[df.SepsisLabel == 1].groupby("patient_id").hour.min() - DT_OPT
    return df.patient_id.map(first).to_numpy(dtype=float)  # NaN for non-septic


def sample_weights(df: pd.DataFrame) -> np.ndarray:
    """Up-weight rows where the utility of a correct call is largest.
    Positive rows: |utility(pred=1) - utility(pred=0)| around onset; negatives: 1."""
    ts = t_sepsis_per_row(df)
    h = df.hour.to_numpy()
    gain = row_utility(h, ts, np.ones(len(h), bool)) - row_utility(h, ts, np.zeros(len(h), bool))
    w = np.ones(len(h))
    pos = df.SepsisLabel.to_numpy() == 1
    w[pos] = np.clip(np.abs(gain[pos]) * 2, 0.5, 4.0)
    return w


def row_utility(hour: np.ndarray, ts: np.ndarray, pred: np.ndarray) -> np.ndarray:
    """Vectorised version of the official compute_prediction_utility, row by row."""
    u = np.zeros(len(hour))
    septic = ~np.isnan(ts)
    rel = hour - np.where(septic, ts, 0)
    inwin = septic & (rel <= DT_LATE)
    early = rel <= DT_OPT
    tp = inwin & pred
    fn = inwin & ~pred
    u[tp & early] = np.maximum(M1 * rel[tp & early] + B1, -0.05)
    u[tp & ~early] = M2 * rel[tp & ~early] + B2
    u[fn & ~early] = M3 * rel[fn & ~early] + B3
    u[~septic & pred] = -0.05
    return u


def normalized_utility(hour, ts, pred) -> float:
    septic = ~np.isnan(ts)
    rel = hour - np.where(septic, ts, 0)
    best = septic & (rel > DT_EARLY - 1) & (rel <= DT_LATE)  # [t_sepsis-12, t_sepsis+3]
    obs = row_utility(hour, ts, pred).sum()
    opt = row_utility(hour, ts, best).sum()
    none = row_utility(hour, ts, np.zeros(len(hour), bool)).sum()
    return float((obs - none) / (opt - none))


def best_threshold(hour, ts, score) -> tuple[float, float]:
    grid = np.unique(np.quantile(score, np.linspace(0.80, 0.995, 60)))
    res = [(normalized_utility(hour, ts, score >= t), t) for t in grid]
    u, t = max(res)
    return float(t), float(u)


def patient_metrics(df: pd.DataFrame, ts: np.ndarray, alert: np.ndarray) -> dict:
    d = pd.DataFrame({"pid": df.patient_id.to_numpy(), "hour": df.hour.to_numpy(), "ts": ts, "alert": alert})
    sep = d[~np.isnan(d.ts)]
    first_alert = sep[sep.alert & (sep.hour <= sep.ts + DT_LATE)].groupby("pid").hour.min()
    tsp = sep.groupby("pid").ts.first()
    lead = (tsp.reindex(first_alert.index) - first_alert)
    late_onset = tsp[tsp >= 12].index  # first positive label at hour >= 6
    in_win = sep[sep.alert & (sep.hour >= sep.ts + DT_EARLY) & (sep.hour <= sep.ts)].pid.unique()
    non = d[np.isnan(d.ts)]
    return {
        "septic_patients": int(len(tsp)),
        "septic_detected_pct": round(100 * len(first_alert) / len(tsp), 1),
        "septic_detected_before_onset_pct": round(100 * (lead >= 0).sum() / len(tsp), 1),
        "septic_alert_within_12h_before_onset_pct": round(100 * len(in_win) / len(tsp), 1),
        "median_lead_hours_when_detected_before_onset": float(lead[lead >= 0].median()) if (lead >= 0).any() else None,
        "late_onset_patients(first label >= hour 6)": int(len(late_onset)),
        "late_onset_detected_before_onset_pct": round(100 * (lead.reindex(late_onset) >= 0).sum() / max(len(late_onset), 1), 1),
        "nonseptic_patients": int(non.pid.nunique()),
        "nonseptic_with_any_alert_pct": round(100 * non.groupby("pid").alert.any().mean(), 1),
        "false_alerts_per_patient_day": round(float(non.alert.sum() / (len(non) / 24)), 2),
    }


def baseline_scores(df: pd.DataFrame) -> dict[str, np.ndarray]:
    resp, sbp, hr, spo2, temp = (df[c].to_numpy() for c in ["Resp", "SBP", "HR", "O2Sat", "Temp"])
    qsofa = (np.nan_to_num(resp) >= 22).astype(int) + ((sbp <= 100) & ~np.isnan(sbp)).astype(int)

    def bands(x, cuts):  # cuts: list of (low, high, points) applied in order
        p = np.zeros(len(x))
        for lo, hi, pts in cuts:
            p[(x >= lo) & (x <= hi)] = pts
        return p
    news = (bands(resp, [(0, 8, 3), (9, 11, 1), (21, 24, 2), (25, 99, 3)])
            + bands(spo2, [(0, 91, 3), (92, 93, 2), (94, 95, 1)])
            + bands(sbp, [(0, 90, 3), (91, 100, 2), (101, 110, 1), (220, 999, 3)])
            + bands(hr, [(0, 40, 3), (41, 50, 1), (91, 110, 1), (111, 130, 2), (131, 999, 3)])
            + bands(temp, [(0, 35.0, 3), (35.05, 36.0, 1), (38.05, 39.0, 1), (39.05, 99, 2)]))
    return {"qSOFA_partial(resp+sbp)": qsofa.astype(float), "NEWS2_partial(no AVPU/O2)": news}


def evaluate(name, a_df, a_ts, a_score, b_df, b_ts, b_score) -> dict:
    thr, u_a = best_threshold(a_df.hour.to_numpy(), a_ts, a_score)
    alert = b_score >= thr
    y = b_df.SepsisLabel.to_numpy()
    return {
        "model": name,
        "threshold": round(thr, 4),
        "A_utility_at_threshold": round(u_a, 4),
        "B_AUROC": round(float(roc_auc_score(y, b_score)), 4),
        "B_AUPRC": round(float(average_precision_score(y, b_score)), 4),
        "B_utility": round(normalized_utility(b_df.hour.to_numpy(), b_ts, alert), 4),
        "B_patient_level": patient_metrics(b_df, b_ts, alert),
    }


def main(path: Path, out: Path, drop: list[str]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(path)
    feats = [c for c in df.columns if c not in ID_COLS and c not in drop]
    print(f"dropped: {drop or 'none'} | features: {len(feats)}", flush=True)
    A = df[df.set == "A"].reset_index(drop=True)
    B = df[df.set == "B"].reset_index(drop=True)
    if CURATE:
        n0, p0 = len(A), A.patient_id.nunique()
        first_pos = A[A.hour == 0].set_index("patient_id").SepsisLabel
        ts_tmp = t_sepsis_per_row(A)
        keep = ~A.patient_id.map(first_pos).eq(1).to_numpy() & ~(A.hour.to_numpy() > ts_tmp)
        A = A[keep].reset_index(drop=True)
        print(f"curated A: {p0 - A.patient_id.nunique()} admission-positive patients and "
              f"{n0 - len(A)} rows removed in total", flush=True)
    ts_A, ts_B = t_sepsis_per_row(A), t_sepsis_per_row(B)
    pos = A.SepsisLabel.mean()
    params = dict(PARAMS, scale_pos_weight=(1 - pos) / pos)

    params.update(EXTRA_PARAMS)
    XA = A[feats].to_numpy(np.float32)
    yA = A.SepsisLabel.to_numpy()
    wA = sample_weights(A) if WEIGHTED else None
    oof = np.zeros(len(A))
    iters = []
    for k, (tr, va) in enumerate(GroupKFold(n_splits=5).split(XA, groups=A.patient_id)):
        dtr = lgb.Dataset(XA[tr], yA[tr], weight=None if wA is None else wA[tr], feature_name=feats)
        dva = lgb.Dataset(XA[va], yA[va], feature_name=feats, reference=dtr)
        m = lgb.train(params, dtr, 3000, valid_sets=[dva],
                      callbacks=[lgb.early_stopping(100, verbose=False)])
        oof[va] = m.predict(XA[va], num_iteration=m.best_iteration)
        iters.append(m.best_iteration)
        print(f"fold {k}: best_iter={m.best_iteration} AUPRC={average_precision_score(yA[va], oof[va]):.4f}", flush=True)
        del dtr, dva, m

    final = lgb.train(params, lgb.Dataset(XA, yA, weight=wA, feature_name=feats), int(np.mean(iters)))
    final.save_model(str(out / "lgbm_v0.txt"))
    del XA
    score_B = final.predict(B[feats].to_numpy(np.float32))

    results = {
        "features": len(feats),
        "cv_A": {"AUROC": round(float(roc_auc_score(A.SepsisLabel, oof)), 4),
                 "AUPRC": round(float(average_precision_score(A.SepsisLabel, oof)), 4),
                 "best_iterations": iters},
        "models": [evaluate("LightGBM_v0 (vitals only)", A, ts_A, oof, B, ts_B, score_B)],
    }
    bA, bB = baseline_scores(A), baseline_scores(B)
    for name in bA:
        results["models"].append(evaluate(name, A, ts_A, bA[name], B, ts_B, bB[name]))

    imp = pd.Series(final.feature_importance("gain"), index=feats).sort_values(ascending=False)
    (imp / imp.sum() * 100).round(2).head(25).to_csv(out / "feature_importance_top25.csv", header=["gain_pct"])
    pd.DataFrame({"patient_id": B.patient_id, "hour": B.hour, "SepsisLabel": B.SepsisLabel,
                  "risk": score_B.astype("float32")}).to_parquet(out / "predictions_B.parquet", index=False)
    pd.DataFrame({"patient_id": A.patient_id, "hour": A.hour, "SepsisLabel": A.SepsisLabel,
                  "risk": oof.astype("float32")}).to_parquet(out / "oof_A.parquet", index=False)
    (out / "metrics.json").write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))
    print("\nTop 15 features (gain %):")
    print((imp / imp.sum() * 100).round(2).head(15).to_string())


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3].split(",") if len(sys.argv) > 3 else [])
