"""Causal sliding-window features for PhysioNet 2019 (vitals-only v0).

Every feature at hour t uses only rows <= t of the same patient (no look-ahead).
LightGBM handles remaining NaN natively, so no median imputation is applied here.

Ward simulation: --keep-every K keeps a vital measurement only at hours where
hour % K == 0 (other measurements are dropped before filling), mimicking a ward
that charts vitals every K hours.

Options:
  --window W      rolling window length in hours (deltas use W//2 and W); default 6
  --labs          add 5 labs (last value, hours since, change from previous measurement)
  --lab-every L   keep only the first measurement of each lab per L-hour block
                  (simulates a ward that draws labs every L hours)

Usage: python -I scripts/features.py <in_parquet> <out_parquet> [--keep-every K] [--window W] [--labs] [--lab-every L]
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

VITALS = ["HR", "O2Sat", "Temp", "SBP", "MAP", "DBP", "Resp"]
STATIC = ["Age", "Gender", "HospAdmTime", "ICULOS"]
LABS = ["Lactate", "WBC", "Creatinine", "Platelets", "Bilirubin_total"]
EXTRA = False
RANGES = {"HR": (20, 250), "O2Sat": (50, 100), "Temp": (30, 43), "SBP": (40, 260),
          "MAP": (20, 200), "DBP": (10, 180), "Resp": (3, 70)}


def shifted(g, col: str, k: int) -> np.ndarray:
    return g[col].shift(k).to_numpy(dtype="float32")


def lab_features(df: pd.DataFrame, lab_every: int | None) -> dict[str, np.ndarray]:
    feats = {}
    pid, hour = df["patient_id"], df["hour"].to_numpy()
    for lab in LABS:
        measured = df[lab].notna()
        if lab_every:
            block = df["hour"] // lab_every
            first_in_block = measured.astype(int).groupby([pid, block]).cumsum() == 1
            measured = measured & first_in_block
        val = df[lab].where(measured)
        feats[lab] = val.groupby(pid).ffill().to_numpy(dtype="float32")
        last_hour = pd.Series(np.where(measured, hour, np.nan)).groupby(pid).ffill()
        feats[f"{lab}_hours_since"] = (hour - last_hour.to_numpy()).astype("float32")
        m = val.dropna()
        prev = m.groupby(pid[m.index]).shift(1)
        delta = pd.Series(np.nan, index=df.index)
        delta[m.index] = m - prev
        feats[f"{lab}_change"] = delta.groupby(pid).ffill().to_numpy(dtype="float32")
    return feats


def build(df: pd.DataFrame, keep_every: int | None, window: int = 6,
          labs: bool = False, lab_every: int | None = None) -> pd.DataFrame:
    WINDOW = window
    df = df.sort_values(["patient_id", "hour"]).reset_index(drop=True)
    for v, (lo, hi) in RANGES.items():
        df[v] = df[v].where(df[v].between(lo, hi))
    if keep_every:
        drop = (df["hour"] % keep_every) != 0
        df.loc[drop, VITALS] = np.nan

    out = df[["patient_id", "set", "hour", "SepsisLabel", *STATIC]].copy()
    g_raw = df.groupby("patient_id", sort=False)
    filled = g_raw[VITALS].ffill()
    filled["patient_id"] = df["patient_id"]
    g = filled.groupby("patient_id", sort=False)
    hour = df["hour"].to_numpy()
    feats = {}

    for v in VITALS:
        measured = df[v].notna()
        f = filled[v].to_numpy(dtype="float32")
        feats[f"{v}"] = f
        feats[f"{v}_measured"] = measured.to_numpy(dtype="float32")
        last_hour = pd.Series(np.where(measured, hour, np.nan)).groupby(df["patient_id"]).ffill()
        feats[f"{v}_hours_since"] = (hour - last_hour.to_numpy()).astype("float32")
        # rolling window over the last WINDOW hours (including now), within patient
        stack = np.vstack([f] + [shifted(g, v, k) for k in range(1, WINDOW)])
        with np.errstate(all="ignore"):
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                feats[f"{v}_mean{WINDOW}"] = np.nanmean(stack, axis=0)
                feats[f"{v}_min{WINDOW}"] = np.nanmin(stack, axis=0)
                feats[f"{v}_max{WINDOW}"] = np.nanmax(stack, axis=0)
                feats[f"{v}_std{WINDOW}"] = np.nanstd(stack, axis=0)
        feats[f"{v}_delta{WINDOW // 2}"] = f - shifted(g, v, WINDOW // 2)
        feats[f"{v}_delta{WINDOW}"] = f - shifted(g, v, WINDOW)
        cnt = pd.Series(measured.astype("float32")).groupby(df["patient_id"]).rolling(WINDOW, min_periods=1).sum()
        feats[f"{v}_count{WINDOW}"] = cnt.to_numpy(dtype="float32")
        # deviation from the patient's own running mean (causal baseline)
        s = pd.Series(f)
        csum = s.fillna(0).groupby(df["patient_id"]).cumsum()
        cn = s.notna().astype("float32").groupby(df["patient_id"]).cumsum()
        feats[f"{v}_dev_base"] = (f - (csum / cn.replace(0, np.nan)).to_numpy()).astype("float32")

    with np.errstate(divide="ignore", invalid="ignore"):
        feats["ShockIndex"] = (feats["HR"] / feats["SBP"]).astype("float32")
    feats["PulsePressure"] = feats["SBP"] - feats["DBP"]
    si = pd.Series(feats["ShockIndex"]).groupby(df["patient_id"])
    feats[f"ShockIndex_delta{WINDOW}"] = (feats["ShockIndex"] - si.shift(WINDOW).to_numpy()).astype("float32")
    if labs:
        feats.update(lab_features(df, lab_every))
    if EXTRA:
        # Modified Shock Index (HR/MAP) and least-squares slope over the window (per hour)
        with np.errstate(divide="ignore", invalid="ignore"):
            feats["ModShockIndex"] = (feats["HR"] / feats["MAP"]).astype("float32")
        msi = pd.Series(feats["ModShockIndex"]).groupby(df["patient_id"])
        feats[f"ModShockIndex_delta{WINDOW}"] = (feats["ModShockIndex"] - msi.shift(WINDOW).to_numpy()).astype("float32")
        tpos = np.arange(WINDOW - 1, -1, -1, dtype="float32")[:, None]  # row k = value k hours ago -> time = -k
        for v in VITALS + ["ShockIndex", "ModShockIndex"]:
            src = pd.Series(feats[v]).groupby(df["patient_id"])
            st = np.vstack([feats[v]] + [src.shift(k).to_numpy(dtype="float32") for k in range(1, WINDOW)])
            t = np.where(np.isnan(st), np.nan, -np.arange(WINDOW, dtype="float32")[:, None])
            with np.errstate(all="ignore"):
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    tm, xm = np.nanmean(t, 0), np.nanmean(st, 0)
                    num = np.nansum((t - tm) * (st - xm), 0)
                    den = np.nansum((t - tm) ** 2, 0)
                    n = np.sum(~np.isnan(st), 0)
                    feats[f"{v}_slope{WINDOW}"] = np.where((n >= 3) & (den > 0), num / den, np.nan).astype("float32")
        del tpos

    out = pd.concat([out, pd.DataFrame(feats)], axis=1)
    out[STATIC] = out[STATIC].astype("float32")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("inp")
    ap.add_argument("out")
    ap.add_argument("--keep-every", type=int, default=None)
    ap.add_argument("--window", type=int, default=6)
    ap.add_argument("--labs", action="store_true")
    ap.add_argument("--lab-every", type=int, default=None)
    ap.add_argument("--extra", action="store_true", help="add Modified Shock Index and window slopes")
    a = ap.parse_args()
    global EXTRA
    EXTRA = a.extra
    cols = ["patient_id", "set", "hour", "SepsisLabel", *VITALS, *STATIC] + (LABS if a.labs else [])
    df = pd.read_parquet(a.inp, columns=cols)
    out = build(df, a.keep_every, a.window, a.labs, a.lab_every)
    out.to_parquet(a.out, index=False)
    n_feat = out.shape[1] - 4
    print(f"wrote {a.out}: {len(out):,} rows, {n_feat} feature columns (incl. static)")


if __name__ == "__main__":
    main()
