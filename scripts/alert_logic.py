"""Evaluate alert policies that reduce false alarms, tuned on set A (CV scores) and reported on set B.

Policy = (threshold, N consecutive hours above threshold, R-hour refractory period).
- "Alert state" (trigger): risk >= threshold for N consecutive hours. Patient-level sensitivity
  and false-alert rates use the alert state.
- "Notifications": rising edges of the alert state, with no new notification within R hours of
  the previous one. This is what a nurse would actually receive.

Operating points chosen on A only:
  * utility-optimal threshold for each N
  * lowest threshold whose share of non-septic patients ever alerted on A is <= 30 / 20 / 10 %

Usage: python -I scripts/alert_logic.py <model_dir> [<model_dir> ...]
Reads <model_dir>/oof_A.parquet and predictions_B.parquet; writes <model_dir>/alert_policies.csv.
"""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_spec = importlib.util.spec_from_file_location("tl", Path(__file__).with_name("train_lgbm.py"))
tl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tl)

REFRACTORY = 12
NS = [1, 2, 3]
FA_TARGETS = [30, 20, 10]


def prep(path: Path) -> pd.DataFrame:
    return prep_df(pd.read_parquet(path))


def prep_df(d: pd.DataFrame) -> pd.DataFrame:
    d = d.sort_values(["patient_id", "hour"]).reset_index(drop=True)
    d["ts"] = tl.t_sepsis_per_row(d)
    d["new_pid"] = d.patient_id.ne(d.patient_id.shift())
    return d


def trigger(d: pd.DataFrame, thr: float, n: int) -> np.ndarray:
    above = (d.risk.to_numpy() >= thr)
    s = pd.Series(above)
    run_id = (s.ne(s.shift()) | d.new_pid).cumsum()
    runlen = s.astype(int).groupby(run_id).cumsum().to_numpy()
    return runlen >= n


def notifications(d: pd.DataFrame, trig: np.ndarray, refractory: int) -> int:
    rising = trig & ~np.r_[False, trig[:-1]] | (trig & d.new_pid.to_numpy())
    idx = np.flatnonzero(rising)
    pids, hours = d.patient_id.to_numpy()[idx], d.hour.to_numpy()[idx]
    count, last_pid, last_h = 0, None, -1e9
    for p, h in zip(pids, hours):
        if p != last_pid or h - last_h >= refractory:
            count += 1
            last_pid, last_h = p, h
    return count


def metrics(d: pd.DataFrame, trig: np.ndarray, with_notif: bool = False) -> dict:
    sep = ~np.isnan(d.ts.to_numpy())
    hour, ts = d.hour.to_numpy(), d.ts.to_numpy()
    pid = d.patient_id.to_numpy()
    n_sep = len(np.unique(pid[sep]))
    in_win = sep & trig & (hour >= ts - 12) & (hour <= ts)
    win = pd.DataFrame({"pid": pid[in_win], "lead": (ts - hour)[in_win]}).groupby("pid").lead.max()
    alerted = pd.Series(trig).groupby(pid).any()
    is_sep = pd.Series(sep).groupby(pid).any()
    non_alerted = alerted[~is_sep]
    m = {
        "sens_12h_window_pct": round(100 * len(win) / n_sep, 1),
        "median_lead_h_in_window": float(win.median()) if len(win) else None,
        "nonseptic_alerted_pct": round(100 * non_alerted.mean(), 1),
        "patient_PPV_pct": round(100 * (alerted & is_sep).sum() / max(alerted.sum(), 1), 1),
        "utility": round(tl.normalized_utility(hour, ts, trig), 4),
    }
    if with_notif:
        days = len(d) / 24
        m[f"notifications_per_patient_day(R={REFRACTORY}h)"] = round(notifications(d, trig, REFRACTORY) / days, 3)
        m["alert_hours_per_patient_day(no R)"] = round(trig.sum() / days, 2)
    return m


def run(model_dir: Path) -> pd.DataFrame:
    A, B = prep(model_dir / "oof_A.parquet"), prep(model_dir / "predictions_B.parquet")
    grid = np.unique(np.quantile(A.risk, np.linspace(0.70, 0.998, 45)))
    rows = []
    for n in NS:
        scan = []
        for t in grid:
            m = metrics(A, trigger(A, t, n))
            scan.append((t, m))
        picks = {"utility-optimal": max(scan, key=lambda x: x[1]["utility"])[0]}
        for fa in FA_TARGETS:
            ok = [t for t, m in scan if m["nonseptic_alerted_pct"] <= fa]
            if ok:
                picks[f"nonseptic<= {fa}%"] = min(ok)
        for name, t in picks.items():
            mb = metrics(B, trigger(B, t, n), with_notif=True)
            rows.append({"model": model_dir.name, "policy": name, "N_consecutive_h": n,
                         "threshold": round(float(t), 4), **{f"B_{k}": v for k, v in mb.items()}})
            print(rows[-1], flush=True)
    out = pd.DataFrame(rows)
    out.to_csv(model_dir / "alert_policies.csv", index=False)
    return out


if __name__ == "__main__":
    allres = pd.concat([run(Path(p)) for p in sys.argv[1:]])
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 20)
    print(allres.to_string(index=False))
