"""v2 features: all vitals + all 26 labs, 6h and 24h windows, expanding stats, clinical scores.

All features at hour t use only rows <= t of the same patient (causal). NaN left for LightGBM.
Scores (SIRS, partial qSOFA, partial SOFA, partial NEWS2) are computed on forward-filled values,
with 24h change (delta) to capture ΔSOFA-style deterioration.

Usage: python -I scripts/features_v2.py <in_parquet> <out_parquet>
"""
import sys
import warnings

import numpy as np
import pandas as pd

VITALS = ["HR", "O2Sat", "Temp", "SBP", "MAP", "DBP", "Resp"]
LABS = ["BaseExcess", "HCO3", "FiO2", "pH", "PaCO2", "SaO2", "AST", "BUN", "Alkalinephos",
        "Calcium", "Chloride", "Creatinine", "Bilirubin_direct", "Glucose", "Lactate", "Magnesium",
        "Phosphate", "Potassium", "Bilirubin_total", "TroponinI", "Hct", "Hgb", "PTT", "WBC",
        "Fibrinogen", "Platelets"]
STATIC = ["Age", "Gender", "Unit1", "Unit2", "HospAdmTime", "ICULOS"]
WINDOWS = [6, 24]
RANGES = {"HR": (20, 250), "O2Sat": (50, 100), "Temp": (30, 43), "SBP": (40, 260),
          "MAP": (20, 200), "DBP": (10, 180), "Resp": (3, 70)}
F32 = "float32"


def bands(x, cuts):
    p = np.where(np.isnan(x), np.nan, 0.0)
    for lo, hi, pts in cuts:
        p[(x >= lo) & (x <= hi)] = pts
    return p


def main(inp: str, out: str) -> None:
    df = pd.read_parquet(inp).sort_values(["patient_id", "hour"]).reset_index(drop=True)
    for v, (lo, hi) in RANGES.items():
        df[v] = df[v].where(df[v].between(lo, hi))
    pid = df["patient_id"]
    hour = df["hour"].to_numpy()
    f = {}
    filled = df[VITALS + LABS].groupby(pid).ffill()
    gf = filled.groupby(pid)

    def hours_since(measured):
        last = pd.Series(np.where(measured, hour, np.nan)).groupby(pid).ffill().to_numpy()
        return (hour - last).astype(F32)

    for v in VITALS:
        x = filled[v].to_numpy(F32)
        meas = df[v].notna().to_numpy()
        f[v] = x
        f[f"{v}_hours_since"] = hours_since(meas)
        f[f"{v}_count6"] = pd.Series(meas.astype(F32)).groupby(pid).rolling(6, min_periods=1).sum().to_numpy(F32)
        shifts = [x] + [gf[v].shift(k).to_numpy(F32) for k in range(1, max(WINDOWS))]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            for w in WINDOWS:
                st = np.vstack(shifts[:w])
                f[f"{v}_mean{w}"] = np.nanmean(st, 0)
                f[f"{v}_min{w}"] = np.nanmin(st, 0)
                f[f"{v}_max{w}"] = np.nanmax(st, 0)
                f[f"{v}_std{w}"] = np.nanstd(st, 0)
                f[f"{v}_delta{w}"] = x - gf[v].shift(w).to_numpy(F32)
        del shifts
        s = pd.Series(x)
        f[f"{v}_cummax"] = s.groupby(pid).cummax().to_numpy(F32)
        f[f"{v}_cummin"] = s.groupby(pid).cummin().to_numpy(F32)
        cs = s.fillna(0).groupby(pid).cumsum()
        cn = s.notna().astype(F32).groupby(pid).cumsum()
        f[f"{v}_dev_base"] = (x - (cs / cn.replace(0, np.nan)).to_numpy()).astype(F32)

    for lab in LABS:
        meas = df[lab].notna()
        f[lab] = filled[lab].to_numpy(F32)
        f[f"{lab}_hours_since"] = hours_since(meas.to_numpy())
        f[f"{lab}_n"] = meas.astype(F32).groupby(pid).cumsum().to_numpy(F32)
        m = df.loc[meas, lab]
        d = pd.Series(np.nan, index=df.index)
        d[m.index] = m - m.groupby(pid[m.index]).shift(1)
        f[f"{lab}_change"] = d.groupby(pid).ffill().to_numpy(F32)

    hr, rr, tmp, sbp, mp, dbp, spo2 = (f[v] for v in ["HR", "Resp", "Temp", "SBP", "MAP", "DBP", "O2Sat"])
    wbc, plt, bil, cre, fio2 = (f[v] for v in ["WBC", "Platelets", "Bilirubin_total", "Creatinine", "FiO2"])
    with np.errstate(divide="ignore", invalid="ignore"):
        f["ShockIndex"] = (hr / sbp).astype(F32)
        f["PulsePressure"] = (sbp - dbp).astype(F32)
        f["BUN_Creat"] = (f["BUN"] / cre).astype(F32)
        fio2_frac = np.where(fio2 > 1, fio2 / 100, fio2)
        f["SpO2_FiO2"] = (spo2 / fio2_frac).astype(F32)
    f["SIRS"] = ((hr > 90).astype(F32) + (rr > 20) + ((tmp > 38) | (tmp < 36)) + ((wbc > 12) | (wbc < 4))).astype(F32)
    f["qSOFA_p"] = ((rr >= 22).astype(F32) + (sbp <= 100)).astype(F32)
    sofa = (bands(plt, [(100, 149.99, 1), (50, 99.99, 2), (20, 49.99, 3), (0, 19.99, 4)])
            + bands(bil, [(1.2, 1.99, 1), (2, 5.99, 2), (6, 11.99, 3), (12, 1e9, 4)])
            + bands(cre, [(1.2, 1.99, 1), (2, 3.49, 2), (3.5, 4.99, 3), (5, 1e9, 4)]))
    f["SOFA_p"] = np.nan_to_num(sofa).astype(F32) + (mp < 70)
    f["NEWS_p"] = np.nansum(np.vstack([
        bands(rr, [(0, 8, 3), (9, 11, 1), (21, 24, 2), (25, 99, 3)]),
        bands(spo2, [(0, 91, 3), (92, 93, 2), (94, 95, 1)]),
        bands(sbp, [(0, 90, 3), (91, 100, 2), (101, 110, 1), (220, 999, 3)]),
        bands(hr, [(0, 40, 3), (41, 50, 1), (91, 110, 1), (111, 130, 2), (131, 999, 3)]),
        bands(tmp, [(0, 35.0, 3), (35.05, 36.0, 1), (38.05, 39.0, 1), (39.05, 99, 2)])]), 0).astype(F32)
    for sc in ["ShockIndex", "SIRS", "qSOFA_p", "SOFA_p", "NEWS_p"]:
        s = pd.Series(f[sc]).groupby(pid)
        f[f"{sc}_delta24"] = (f[sc] - s.shift(24).to_numpy()).astype(F32)
        f[f"{sc}_max24"] = pd.Series(f[sc]).groupby(pid).rolling(24, min_periods=1).max().to_numpy(F32)

    outdf = pd.concat([df[["patient_id", "set", "hour", "SepsisLabel"]],
                       df[STATIC].astype(F32), pd.DataFrame(f)], axis=1)
    outdf.to_parquet(out, index=False)
    print(f"wrote {out}: {len(outdf):,} rows, {outdf.shape[1] - 4} features")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
