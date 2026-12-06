"""Unified evaluation of saved model scores (same metrics for every model).

Ranking:   AUROC, AUPRC, AUPRC / prevalence.
Utility:   official PhysioNet 2019 normalised utility at the A-optimal threshold.
Episodes (teammate's definition, CAPSTONE_PAPER_MONGOLIA.md):
  an alert episode = a contiguous run of hours with risk >= threshold;
  it is a true episode if it STARTS within [t_onset-12, t_onset] (t_onset = first label hour + 6);
  encounter sensitivity = septic patients with >= 1 true episode;
  lead = t_onset - start of the first true episode (median over detected patients);
  false episodes = all other episodes; reported per bed-day (24 patient-hours); episode PPV.
Also the lenient "alert active somewhere in the 12 h window" sensitivity and the share of non-septic
patients ever alerted.

Hourly view (teacher's "false positives at fixed sensitivity"): hourly recall of positive-label
hours and false-positive alert hours per patient-day. Early warning time = hours from the earliest
alert in the 48 h before onset to onset, among patients alerted in the 12 h window.

Thresholds are chosen on A cross-validation scores only, for four policies:
  sens80_encounter : highest threshold where >= 80% of septic patients have an alert active in the 12 h window on A
  sens80_hourly    : highest threshold with hourly recall >= 80% on A
  budget           : lowest threshold with <= 0.25 false episodes per bed-day on A (strict episodes)
  utility          : A-optimal official utility

Usage: python -I scripts/eval_suite.py <dev|test> <out_csv> name=model[+model...] [...]
"""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

_s = importlib.util.spec_from_file_location("tl", Path(__file__).with_name("train_lgbm.py"))
tl = importlib.util.module_from_spec(_s)
_s.loader.exec_module(tl)


import os
# MAX_ICULOS=60 -> keep only hours whose raw ICULOS <= 60 ("clean hours" without the record-length artifact).
# Onset time is computed from the full record before filtering.
MAX_ICULOS = float(os.environ.get("MAX_ICULOS", "inf"))
_ICU = None


def combined(models, fname):
    global _ICU
    # align models on (patient_id, hour); keep only rows every model scored (e.g. GRU's A scores
    # cover only its 20% validation split). Onset time is computed from the label of those rows.
    out = None
    for i, m in enumerate(models):
        d = pd.read_parquet(f"results/model_{m}/{fname}")[["patient_id", "hour", "SepsisLabel", "risk"]]
        d = d.rename(columns={"risk": f"r{i}"})
        out = d if out is None else out.merge(d.drop(columns="SepsisLabel"), on=["patient_id", "hour"], how="inner")
    out = out.sort_values(["patient_id", "hour"]).reset_index(drop=True)
    out["risk"] = out[[f"r{i}" for i in range(len(models))]].astype(float).mean(axis=1)
    out = out.drop(columns=[f"r{i}" for i in range(len(models))])
    out["ts"] = tl.t_sepsis_per_row(out)
    if np.isfinite(MAX_ICULOS):
        if _ICU is None:
            _ICU = pd.read_parquet("data/physionet2019.parquet", columns=["patient_id", "hour", "ICULOS"])
        out = out.merge(_ICU, on=["patient_id", "hour"], how="left")
        out = out[out.ICULOS <= MAX_ICULOS].drop(columns="ICULOS").reset_index(drop=True)
    out["new_pid"] = out.patient_id.ne(out.patient_id.shift()).to_numpy()
    return out


def episodes(d, thr):
    on = d.risk.to_numpy() >= thr
    prev = np.r_[False, on[:-1]] & ~d.new_pid.to_numpy()
    start = on & ~prev
    return on, start


def policy_metrics(d, thr):
    on, start = episodes(d, thr)
    hour, ts, pid = d.hour.to_numpy(), d.ts.to_numpy(), d.patient_id.to_numpy()
    sep = ~np.isnan(ts)
    tp_start = start & sep & (hour >= ts - 12) & (hour <= ts)
    n_sep = len(np.unique(pid[sep]))
    first_tp = pd.Series(hour[tp_start]).groupby(pid[tp_start]).min()
    lead = pd.Series(ts[tp_start]).groupby(pid[tp_start]).first() - first_tp
    n_eps, n_tp_eps = int(start.sum()), int(tp_start.sum())
    lenient = sep & on & (hour >= ts - 12) & (hour <= ts)
    non_alert = pd.Series(on[~sep]).groupby(pid[~sep]).any()
    y = d.SepsisLabel.to_numpy() == 1
    look = sep & on & (hour >= ts - 48) & (hour <= ts)
    ewt = pd.Series(ts[look] - hour[look]).groupby(pid[look]).max()  # earliest alert in 48 h before onset
    ewt = ewt[ewt.index.isin(np.unique(pid[lenient]))]               # among patients alerted in 12 h window
    return {
        "hourly_recall_pct": round(100 * (on & y).sum() / y.sum(), 1),
        "FP_hours_per_patient_day": round((on & ~y).sum() / (len(d) / 24), 2),
        "early_warning_h_median": float(ewt.median()) if len(ewt) else None,
        "enc_sens_pct": round(100 * len(first_tp) / n_sep, 1),
        "median_lead_h": float(lead.median()) if len(lead) else None,
        "episode_PPV_pct": round(100 * n_tp_eps / max(n_eps, 1), 1),
        "false_eps_per_bed_day": round((n_eps - n_tp_eps) / (len(d) / 24), 3),
        "lenient_sens_pct": round(100 * len(np.unique(pid[lenient])) / n_sep, 1),
        "nonseptic_alerted_pct": round(100 * non_alert.mean(), 1),
    }


def choose(A):
    grid = np.unique(np.quantile(A.risk, np.linspace(0.5, 0.999, 120)))
    rows = [(t, policy_metrics(A, t)) for t in grid]
    enc80 = [t for t, m in rows if m["lenient_sens_pct"] >= 80]
    hour80 = [t for t, m in rows if m["hourly_recall_pct"] >= 80]
    budget = [t for t, m in rows if m["false_eps_per_bed_day"] <= 0.25]
    thr_u, _ = tl.best_threshold(A.hour.to_numpy(), A.ts.to_numpy(), A.risk.to_numpy())
    return {"sens80_encounter": max(enc80) if enc80 else float(grid[0]),
            "sens80_hourly": max(hour80) if hour80 else float(grid[0]),
            "budget": min(budget) if budget else float(grid[-1]),
            "utility": thr_u}


def main(which, out_csv, specs):
    rows = []
    for spec in specs:
        name, models = spec.split("=")
        A = combined(models.split("+"), "oof_A.parquet")
        B = combined(models.split("+"), "predictions_B.parquet")
        odd = B.patient_id.str[1:].astype(int) % 2 == 1
        S = B[odd if which == "test" else ~odd].reset_index(drop=True)
        S["new_pid"] = S.patient_id.ne(S.patient_id.shift()).to_numpy()
        prev = S.SepsisLabel.mean()
        ap = average_precision_score(S.SepsisLabel, S.risk)
        thr = choose(A)
        base = {"model": name, "subset": f"B-{which}", "AUROC": round(roc_auc_score(S.SepsisLabel, S.risk), 4),
                "AUPRC": round(ap, 4), "AUPRC_x_prev": round(ap / prev, 2),
                "utility": round(tl.normalized_utility(S.hour.to_numpy(), S.ts.to_numpy(), S.risk.to_numpy() >= thr["utility"]), 4)}
        for pol, t in thr.items():
            m = policy_metrics(S, t)
            rows.append({**base, "policy": pol, "threshold": round(float(t), 4), **m})
        print(name, "done", flush=True)
    out = pd.DataFrame(rows)
    out.to_csv(out_csv, index=False)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print(out.to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
