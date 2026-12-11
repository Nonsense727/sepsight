"""Risk-curve forecaster: predicts the deployed model's risk 1..6 hours ahead (for the dashboard chart).

Trained on hospital-B dev patients (even ids) where the deployed model's risks are out-of-sample;
tested once on B-test (odd ids). Target = change in logit risk from hour t to t+k. Inputs = the 99
model features at t (ICULOS dropped) + the risk path (logit at t, t-1..t-6, 3 h / 6 h changes, 6 h
min / max / std). Per horizon three LightGBM models: mean (l2) and quantiles 0.1 / 0.9 (the band).
Baseline to beat: flat (risk stays as it is) with the empirical band (scripts/forecast_backtest.py).
Acceptance for the UI: not worse than flat on MAE at any horizon, band coverage 75-85%.
Usage: python -I scripts/train_forecaster.py  ->  results/forecast/h{k}_{mean,q10,q90}.txt, results/forecast/metrics.json
"""
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/forecast"
DIRS = ["model_cap48_t103", "model_cap48_t102"]
K = 6
LAGS = 6
FLAT_Q = {1: (-.2675, .2612), 2: (-.375, .3561), 3: (-.453, .4328), 4: (-.5144, .4915), 5: (-.5659, .5419), 6: (-.6121, .5872)}


def logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def path_features(df):
    """risk-path inputs from the logit series of each patient (only past and present hours)"""
    g = df.groupby("patient_id").z
    out = pd.DataFrame(index=df.index)
    out["z0"] = df.z
    for j in range(1, LAGS + 1):
        out[f"z_lag{j}"] = g.shift(j)
    out["z_d3"] = df.z - g.shift(3)
    out["z_d6"] = df.z - g.shift(6)
    roll = g.rolling(7, min_periods=1)
    out["z_min7"] = roll.min().reset_index(level=0, drop=True)
    out["z_max7"] = roll.max().reset_index(level=0, drop=True)
    out["z_std7"] = roll.std().reset_index(level=0, drop=True)
    out["n_hours"] = g.cumcount().clip(upper=48)
    return out


def main():
    bs = [lgb.Booster(model_file=str(ROOT / f"results/{d}/lgbm_v0.txt")) for d in DIRS]
    names = bs[0].feature_name()
    f = pd.read_parquet(ROOT / "data/features_v1_cap48.parquet", columns=["patient_id", "hour", "set", *names],
                        filters=[("set", "==", "B")]).sort_values(["patient_id", "hour"]).reset_index(drop=True)
    X = f[names].astype("float32")
    X["ICULOS"] = np.float32(24)
    f["z"] = logit(np.mean([b.predict(X, num_threads=2) for b in bs], axis=0))
    del X
    feat_cols = [n for n in names if n != "ICULOS"]
    P = path_features(f)
    inputs = pd.concat([f[feat_cols].astype("float32"), P.astype("float32")], axis=1)
    in_cols = list(inputs.columns)
    g = f.groupby("patient_id").z
    test = (f.patient_id.str[1:].astype(int) % 2 == 1).to_numpy()
    rng = np.random.default_rng(7)
    metrics = {"inputs": len(in_cols), "horizons": {}}
    # compact on purpose: 18 boosters must fit next to the gateway on a 512 MB cloud instance
    base = dict(learning_rate=0.1, num_leaves=31, min_data_in_leaf=200, feature_fraction=0.5,
                bagging_fraction=0.7, bagging_freq=1, lambda_l2=5.0, num_threads=2, verbose=-1, seed=7)
    for k in range(1, K + 1):
        y = (g.shift(-k) - f.z).to_numpy()
        ok = ~np.isnan(y)
        tr = np.where(ok & ~test)[0]
        tr = rng.choice(tr, size=min(len(tr), 200_000), replace=False)
        te = np.where(ok & test)[0]
        Xtr, ytr = inputs.iloc[tr], y[tr]
        n_va = len(tr) // 10                                  # early stopping on a slice of dev rows
        dtr = lgb.Dataset(Xtr.iloc[n_va:], ytr[n_va:], free_raw_data=False)
        dva = lgb.Dataset(Xtr.iloc[:n_va], ytr[:n_va], reference=dtr)
        preds = {}
        for kind, obj in (("mean", dict(objective="l2")), ("q10", dict(objective="quantile", alpha=0.1)), ("q90", dict(objective="quantile", alpha=0.9))):
            m = lgb.train({**base, **obj}, dtr, num_boost_round=200, valid_sets=[dva],
                          callbacks=[lgb.early_stopping(30, verbose=False)])
            m.save_model(str(OUT / f"h{k}_{kind}.txt"), num_iteration=m.best_iteration)
            preds[kind] = m.predict(inputs.iloc[te], num_iteration=m.best_iteration, num_threads=2)
        z0, zt = f.z.to_numpy()[te], (f.z.to_numpy()[te] + y[te])
        sig = lambda v: 1 / (1 + np.exp(-v))
        p_true = sig(zt)
        mae_model = float(np.mean(np.abs(sig(z0 + preds["mean"]) - p_true)) * 100)
        mae_flat = float(np.mean(np.abs(sig(z0) - p_true)) * 100)
        lo, hi = np.minimum(preds["q10"], preds["q90"]), np.maximum(preds["q10"], preds["q90"])
        cov = float(np.mean((y[te] >= lo) & (y[te] <= hi)))
        flo, fhi = FLAT_Q[k]
        cov_flat = float(np.mean((y[te] >= flo) & (y[te] <= fhi)))
        width = float(np.mean(sig(z0 + hi) - sig(z0 + lo)) * 100)
        width_flat = float(np.mean(sig(z0 + fhi) - sig(z0 + flo)) * 100)
        big = np.abs(p_true - sig(z0)) > 0.02                 # risk moved by > 2 points
        dir_ok = float(np.mean(np.sign(preds["mean"][big]) == np.sign(y[te][big]))) if big.any() else None
        metrics["horizons"][k] = {"MAE_pp_model": round(mae_model, 3), "MAE_pp_flat": round(mae_flat, 3),
                                  "MAE_gain_pct": round(100 * (1 - mae_model / mae_flat), 1),
                                  "band_coverage_model": round(cov, 3), "band_coverage_flat": round(cov_flat, 3),
                                  "band_width_pp_model": round(width, 2), "band_width_pp_flat": round(width_flat, 2),
                                  "direction_right_when_moved_gt2pp": None if dir_ok is None else round(dir_ok, 3),
                                  "test_rows": int(len(te))}
        print(k, json.dumps(metrics["horizons"][k]), flush=True)
    metrics["input_columns"] = in_cols
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=1))


if __name__ == "__main__":
    main()
