"""Backtest simple 1-6 h forecasts of the ML risk curve on hospital B (no training).

Uses the deployed model's hourly risks on hospital B (two Cap48 boosters, ICULOS fixed at 24 h). Patients are split
in two halves by id: the forecast settings and the band quantiles are chosen on the even half and
reported on the odd half. Forecasts use only risks up to hour t.

Result: no damped trend beats persistence, so the dashboard draws a flat line from the current risk with
an 80 % band (10th-90th percentile of the logit change, per horizon, fit half; coverage checked on the other).

Methods (in logit space, so the curve stays in 0-100 %):
  persist          r(t+k) = r(t)
  trend L, phi     OLS slope over the last L hours, damped: logit r(t) + slope * (phi + ... + phi^k)

Usage: python -I scripts/forecast_backtest.py  ->  results/forecast_backtest.json
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
K = 6
THR = 0.0982


def logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def sig(x):
    return 1 / (1 + np.exp(-x))


def load():
    """risks of the deployed model on hospital B: final boosters with ICULOS fixed at 24 h (as the gateway)"""
    import lightgbm as lgb
    f = pd.read_parquet(ROOT / "data/features_v1_cap48.parquet", filters=[("set", "==", "B")])
    f = f.sort_values(["patient_id", "hour"]).reset_index(drop=True)
    bs = [lgb.Booster(model_file=str(ROOT / f"results/{d}/lgbm_v0.txt")) for d in ["model_cap48_t103", "model_cap48_t102"]]
    X = f[bs[0].feature_name()].astype("float32")
    X["ICULOS"] = np.float32(24)
    df = f[["patient_id", "hour"]].copy()
    df["risk"] = np.mean([b.predict(X, num_threads=2) for b in bs], axis=0)
    df["half"] = df.patient_id.str[1:].astype(int) % 2
    return df


def frame(df, L):
    """Per (patient, t): logit now, OLS slope over the last L hours, and the actual risk at t+1..t+K."""
    g = df.groupby("patient_id").risk
    z = logit(df.risk.to_numpy())
    zs = pd.Series(z, index=df.index).groupby(df.patient_id)
    lags = np.stack([zs.shift(j).to_numpy() for j in range(L)], axis=1)       # col j = z(t-j)
    x = -np.arange(L, dtype=float)
    xc = x - x.mean()
    slope = ((lags - lags.mean(axis=1, keepdims=True)) * xc).sum(axis=1) / (xc ** 2).sum()
    fut = np.stack([g.shift(-k).to_numpy() for k in range(1, K + 1)], axis=1)
    ok = ~np.isnan(lags).any(axis=1) & ~np.isnan(fut).any(axis=1)
    return z[ok], slope[ok], fut[ok], df.risk.to_numpy()[ok], df.half.to_numpy()[ok]


def forecast(z, slope, phi):
    steps = np.cumsum([phi ** i for i in range(1, K + 1)])
    return sig(z[:, None] + slope[:, None] * steps[None, :])


def main():
    df = load()
    rows, best = [], None
    for L in [3, 4, 6]:
        z, s, fut, now, half = frame(df, L)
        fit = half == 0
        cands = [("persist", None)] + [("trend", phi) for phi in [0.3, 0.5, 0.7, 0.85, 1.0]]
        for name, phi in cands:
            f = np.repeat(now[:, None], K, axis=1) if name == "persist" else forecast(z, s, phi)
            mae = np.abs(f[fit] - fut[fit]).mean(axis=0) * 100
            rows.append({"L": L, "method": name, "phi": phi, "mae_fit_pp": mae.round(3).tolist(), "mean": float(mae.mean())})
            if name == "trend" and (best is None or mae.mean() < best["mean"]):
                best = {"L": L, "phi": phi, "mean": float(mae.mean())}
    L, phi = best["L"], best["phi"]
    z, s, fut, now, half = frame(df, L)
    f = forecast(z, s, phi)
    pers = np.repeat(now[:, None], K, axis=1)
    fit, test = half == 0, half == 1
    # band: quantiles of the logit residual per horizon, from the fit half
    res = logit(fut[fit]) - logit(f[fit])
    lo, hi = np.quantile(res, 0.1, axis=0), np.quantile(res, 0.9, axis=0)
    cover = ((logit(fut[test]) >= logit(f[test]) + lo) & (logit(fut[test]) <= logit(f[test]) + hi)).mean(axis=0)
    pres = logit(fut[fit]) - logit(pers[fit])             # band for the flat (persistence) forecast
    plo, phi_ = np.quantile(pres, 0.1, axis=0), np.quantile(pres, 0.9, axis=0)
    pz = logit(pers[test])
    pcover = ((logit(fut[test]) >= pz + plo) & (logit(fut[test]) <= pz + phi_)).mean(axis=0)
    hot = test & (now >= THR / 2)                         # hours where the curve is near the alert threshold
    out = {
        "chosen": {"L": L, "phi": phi},
        "band_logit_q10": lo.round(4).tolist(), "band_logit_q90": hi.round(4).tolist(),
        "test_patients": int(df[df.half == 1].patient_id.nunique()), "test_hours": int(test.sum()),
        "mae_pp_test": {"trend": (np.abs(f[test] - fut[test]).mean(axis=0) * 100).round(2).tolist(),
                        "persist": (np.abs(pers[test] - fut[test]).mean(axis=0) * 100).round(2).tolist()},
        "mae_pp_test_near_threshold": {"trend": (np.abs(f[hot] - fut[hot]).mean(axis=0) * 100).round(2).tolist(),
                                       "persist": (np.abs(pers[hot] - fut[hot]).mean(axis=0) * 100).round(2).tolist()},
        "band_coverage_test": cover.round(3).tolist(),
        "persist_band_logit_q10": plo.round(4).tolist(), "persist_band_logit_q90": phi_.round(4).tolist(),
        "persist_band_coverage_test": pcover.round(3).tolist(),
        "grid": rows,
    }
    (ROOT / "results" / "forecast_backtest.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "grid"}, indent=1))


if __name__ == "__main__":
    main()
