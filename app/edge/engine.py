"""Scoring engine of the edge gateway.

For every patient-hour it rebuilds the hourly table the model was trained on (one row per hour
since the first observation, values in the hour they were measured, gaps left empty), calls the
SAME feature code as training (scripts/features.py: build) and the Cap48 transform, then scores
with the final LightGBM ensemble and keeps the top SHAP drivers. NEWS2 is computed from the latest
values. Training/serving parity is tested in app/test_parity.py.
"""
import importlib.util
import json
import math
import os
from datetime import datetime
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from ..codes import LABS, VITALS

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("features", ROOT / "scripts" / "features.py")
features = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(features)

MODEL_DIRS = [ROOT / "results" / "model_cap48_t103", ROOT / "results" / "model_cap48_t102"]
# ICULOS (hours in unit) is fixed at 24 h: in PhysioNet, non-septic records stop near 60 h, so time in
# unit is mostly a dataset artifact. On realistic (clean) hours the fixed model finds more septic
# patients at the same false alarms (scripts/alert_policy.py). SEPSIGHT_ICULOS_FIX=off restores Cap48.
_fix = os.environ.get("SEPSIGHT_ICULOS_FIX", "24")
ICULOS_FIX = None if _fix.lower() == "off" else float(_fix)
# alert threshold, chosen on B-dev: same share of falsely alerted non-septic patients as the old Cap48
# model at 0.0982 (same nurse workload), so the gain shows as more septic patients found
THRESHOLD = 0.0622 if ICULOS_FIX is not None else 0.0982
REFRACTORY_H = 12
CAP = 48


class Model:
    def __init__(self):
        self.boosters = [lgb.Booster(model_file=str(d / "lgbm_v0.txt")) for d in MODEL_DIRS]
        self.names = self.boosters[0].feature_name()
        self.version = "cap48_t103+t102"

    def score(self, X: np.ndarray):
        risk = np.mean([b.predict(X, num_threads=2) for b in self.boosters], axis=0)
        contrib = np.mean([b.predict(X, pred_contrib=True, num_threads=2)[:, :-1] for b in self.boosters], axis=0)
        return risk, contrib


FORECAST_DIR = ROOT / "results" / "forecast"


def _logit(p):
    p = min(max(float(p), 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def _sig(z):
    return 1 / (1 + math.exp(-z))


class Forecaster:
    """Risk 1..6 h ahead for the chart (scripts/train_forecaster.py): mean + 10/90 % quantiles of the change in
    logit risk, from the model features and the recent risk path. Beat the flat forecast on hospital-B test
    patients at every horizon (MAE -7..-18 %). Display only: never used for alerts."""
    K = 6

    def __init__(self):
        meta = json.loads((FORECAST_DIR / "metrics.json").read_text())
        self.cols = meta["input_columns"]
        self.m = {(k, kind): lgb.Booster(model_file=str(FORECAST_DIR / f"h{k}_{kind}.txt"))
                  for k in range(1, self.K + 1) for kind in ("mean", "q10", "q90")}

    @staticmethod
    def available() -> bool:
        return os.environ.get("SEPSIGHT_FORECAST", "1") == "1" and (FORECAST_DIR / "metrics.json").exists()

    def predict(self, feats: dict, risks: dict, hour: int) -> list:
        """feats: model features at `hour`; risks: {hour: risk} for this patient up to `hour` (inclusive)."""
        z = {h: _logit(r) for h, r in risks.items() if hour - 6 <= h <= hour}
        z0 = z[hour]
        path = {"z0": z0, "n_hours": min(hour, 48)}
        for j in range(1, 7):
            path[f"z_lag{j}"] = z.get(hour - j, np.nan)
        path["z_d3"] = z0 - z[hour - 3] if hour - 3 in z else np.nan
        path["z_d6"] = z0 - z[hour - 6] if hour - 6 in z else np.nan
        w = list(z.values())
        path["z_min7"], path["z_max7"] = min(w), max(w)
        path["z_std7"] = float(np.std(w, ddof=1)) if len(w) > 1 else np.nan
        x = np.array([[feats.get(c, path.get(c, np.nan)) for c in self.cols]], dtype=np.float32)
        out = []
        for k in range(1, self.K + 1):
            mid, a, b = (float(self.m[(k, kind)].predict(x, num_threads=1)[0]) for kind in ("mean", "q10", "q90"))
            out.append({"h": k, "mid": round(_sig(z0 + mid), 5), "lo": round(_sig(z0 + min(a, b)), 5), "hi": round(_sig(z0 + max(a, b)), 5)})
        return out


def hourly_table(pid: str, obs: pd.DataFrame, info: dict, upto_hour: int) -> pd.DataFrame:
    """obs: rows (hour, name, value). Returns the raw hourly frame in PhysioNet layout, hours 0..upto."""
    h = pd.DataFrame({"hour": np.arange(upto_hour + 1)})
    if len(obs):
        # several values in one hour (e.g. minute data): keep the hour mean, like an hourly chart
        wide = obs.pivot_table(index="hour", columns="name", values="value", aggfunc="mean")
        h = h.merge(wide, left_on="hour", right_index=True, how="left")
    for c in VITALS + LABS:
        if c not in h:
            h[c] = np.nan
    h["patient_id"], h["set"], h["SepsisLabel"] = pid, "LIVE", 0
    h["Age"], h["Gender"] = info["age"], info["gender"]
    h["HospAdmTime"] = info["hosp_adm_time"]
    h["ICULOS"] = h["hour"] + info["iculos0"]
    # the training data were stored as float32: compute in the same precision, otherwise a lab
    # "change" can differ by one float32 step and fall on the other side of a tree split
    num = VITALS + LABS + ["Age", "Gender", "HospAdmTime"]
    h[num] = h[num].astype("float32")
    return h


def featurize(h: pd.DataFrame, names: list[str]) -> pd.DataFrame:
    f = features.build(h, keep_every=None, labs=True)
    hs = [c for c in f.columns if c.endswith("_hours_since")]
    f["ICULOS"] = f["ICULOS"].clip(upper=CAP) if ICULOS_FIX is None else ICULOS_FIX
    f[hs] = f[hs].clip(upper=CAP)
    return f[["hour", *names]]


# ---------------- NEWS2 (RCP 2017, SpO2 scale 1) ----------------
def _band(x, bands):
    for lo, hi, pts in bands:
        if lo <= x <= hi:
            return pts
    return 0


def news2(v: dict, o2: bool | None = None, avpu: str | None = None) -> dict:
    parts, missing = {}, []
    spec = {
        "Resp": [(-1e9, 8, 3), (9, 11, 1), (12, 20, 0), (21, 24, 2), (25, 1e9, 3)],
        "O2Sat": [(-1e9, 91, 3), (92, 93, 2), (94, 95, 1), (96, 1e9, 0)],
        "SBP": [(-1e9, 90, 3), (91, 100, 2), (101, 110, 1), (111, 219, 0), (220, 1e9, 3)],
        "HR": [(-1e9, 40, 3), (41, 50, 1), (51, 90, 0), (91, 110, 1), (111, 130, 2), (131, 1e9, 3)],
        "Temp": [(-1e9, 35.0, 3), (35.01, 36.0, 1), (36.01, 38.0, 0), (38.01, 39.0, 1), (39.01, 1e9, 2)],
    }
    for k, b in spec.items():
        x = v.get(k)
        if x is None or (isinstance(x, float) and math.isnan(x)):
            missing.append(k)
        else:
            parts[k] = _band(round(x) if k != "Temp" else x, b)
    if o2 is None:
        missing.append("O2")
    else:
        parts["O2"] = 2 if o2 else 0
    if avpu is None:
        missing.append("AVPU")
    else:
        parts["AVPU"] = 0 if avpu == "A" else 3
    total = sum(parts.values())
    level = "high" if total >= 7 else "medium" if total >= 5 or 3 in parts.values() else "low" if total >= 1 else "none"
    return {"total": total, "level": level, "parts": parts, "missing": missing}


# hospital's own action table (the NEWS sheet the doctors shared): re-check interval in hours
RECHECK_H = {"none": 12, "low": 4, "medium": 1, "high": 1}
ROUTINE_H = 2   # doctors: ward vitals are taken every 2 hours


def recheck_hours(level: str) -> float:
    return min(ROUTINE_H, RECHECK_H[level])


def drivers(contrib_row: np.ndarray, x_row: np.ndarray, names: list[str], k: int = 5):
    order = np.argsort(-np.abs(contrib_row))
    idx = [j for j in order if not (ICULOS_FIX is not None and names[j] == "ICULOS")][:k]   # a constant is not a reason
    return [{"feature": names[j], "shap": round(float(contrib_row[j]), 4),
             "value": None if np.isnan(x_row[j]) else round(float(x_row[j]), 3)} for j in idx]


def hour_of(when: datetime, first: datetime) -> int:
    return int((when - first).total_seconds() // 3600)


def dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False)
