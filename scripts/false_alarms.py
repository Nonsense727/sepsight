"""Who gets the false alarms? Non-septic patients alerted by the deployed policy, compared with
non-septic patients never alerted, and with septic patients alerted before onset (B-test).

Deployed policy: LightGBM x2 Cap48, ICULOS fixed 24, threshold 0.0622, alert = first hour risk >= t.
For each alerted patient the alert hour is described with what a nurse would see at that hour
(last observed values): partial NEWS2, abnormal vitals, organ-dysfunction labs; for never-alerted
non-septic patients a random hour of their stay is used. Also the exact pitch numbers (sensitivity,
false-alarm share, lead time distribution).
Usage: python -I scripts/false_alarms.py  ->  results/false_alarms.json
"""
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DIRS = ["model_cap48_t103", "model_cap48_t102"]
THR = 0.0622


def main():
    bs = [lgb.Booster(model_file=str(ROOT / f"results/{d}/lgbm_v0.txt")) for d in DIRS]
    names = bs[0].feature_name()
    f = pd.read_parquet(ROOT / "data/features_v1_cap48.parquet", columns=["patient_id", "hour", "SepsisLabel", "set", *names],
                        filters=[("set", "==", "B")])
    f = f[f.patient_id.str[1:].astype(int) % 2 == 1].sort_values(["patient_id", "hour"]).reset_index(drop=True)
    X = f[names].astype("float32")
    X["ICULOS"] = np.float32(24)
    f["risk"] = np.mean([b.predict(X, num_threads=2) for b in bs], axis=0)
    f = f[["patient_id", "hour", "SepsisLabel", "risk"]]
    raw = pd.read_parquet(ROOT / "data/physionet2019.parquet", filters=[("set", "==", "B")],
                          columns=["patient_id", "hour", "HR", "SBP", "Resp", "Temp", "O2Sat", "Lactate", "WBC", "Creatinine", "Platelets", "Bilirubin_total"])
    raw = raw.sort_values(["patient_id", "hour"])
    ff = raw.groupby("patient_id").ffill()                                  # what is on the chart at that hour
    ff["patient_id"], ff["hour"] = raw.patient_id.values, raw.hour.values
    news = pd.read_parquet(ROOT / "results/model_base_NEWS2/predictions_B.parquet")[["patient_id", "hour", "risk"]].rename(columns={"risk": "news2"})
    d = f.merge(ff, on=["patient_id", "hour"]).merge(news, on=["patient_id", "hour"])
    onset = d[d.SepsisLabel == 1].groupby("patient_id").hour.min() + 6
    d["onset"] = d.patient_id.map(onset)
    d["alert"] = d.risk >= THR
    first = d[d.alert].groupby("patient_id").hour.min()

    def describe(rows):
        r = rows
        out = {"patients": int(len(r)),
               "NEWS2 median": float(r.news2.median()), "NEWS2 >= 5 (%)": round(100 * (r.news2 >= 5).mean(), 1),
               "HR > 100 (%)": round(100 * (r.HR > 100).mean(), 1), "SBP < 100 (%)": round(100 * (r.SBP < 100).mean(), 1),
               "Resp >= 22 (%)": round(100 * (r.Resp >= 22).mean(), 1), "Temp > 38 or < 36 (%)": round(100 * ((r.Temp > 38) | (r.Temp < 36)).mean(), 1),
               "Lactate > 2 (%)": round(100 * (r.Lactate > 2).mean(), 1), "WBC > 12 or < 4 (%)": round(100 * ((r.WBC > 12) | (r.WBC < 4)).mean(), 1),
               "Creatinine >= 2 (%)": round(100 * (r.Creatinine >= 2).mean(), 1), "Platelets < 100 (%)": round(100 * (r.Platelets < 100).mean(), 1),
               "Bilirubin >= 2 (%)": round(100 * (r.Bilirubin_total >= 2).mean(), 1)}
        organ = (r.SBP < 100) | (r.Lactate > 2) | (r.Creatinine >= 2) | (r.Platelets < 100) | (r.Bilirubin_total >= 2)
        out["at least one organ-dysfunction sign (%)"] = round(100 * organ.mean(), 1)
        out["NEWS2>=5 or organ sign (%)"] = round(100 * ((r.news2 >= 5) | organ).mean(), 1)
        return out

    idx = d.set_index(["patient_id", "hour"])
    sep_ids, non_ids = set(onset.index), set(d.patient_id) - set(onset.index)
    fp = [p for p in first.index if p in non_ids]
    tp = [p for p in first.index if p in sep_ids and first[p] <= onset[p]]
    rng = np.random.default_rng(7)
    tn_ids = [p for p in non_ids if p not in set(fp)]
    tn_rows = d[d.patient_id.isin(tn_ids)].groupby("patient_id").apply(lambda g: g.iloc[rng.integers(len(g))])
    res = {"false_alarm_patients_at_alert": describe(idx.loc[[(p, first[p]) for p in fp]]),
           "true_alarm_septic_at_alert": describe(idx.loc[[(p, first[p]) for p in tp]]),
           "never_alerted_nonseptic_random_hour": describe(tn_rows)}
    lead = pd.Series({p: onset[p] - first[p] for p in tp})
    n_sep = len(sep_ids)
    res["pitch_numbers"] = {
        "septic_patients": n_sep, "alerted_before_onset": len(tp), "sensitivity_pct": round(100 * len(tp) / n_sep, 1),
        "nonseptic_patients": len(non_ids), "false_alarm_patients": len(fp), "false_alarm_pct": round(100 * len(fp) / len(non_ids), 1),
        "PPV_pct": round(100 * len(tp) / (len(tp) + len(fp)), 1),
        "lead_h_median": float(lead.median()), "lead_h_mean": round(float(lead.mean()), 1),
        "lead_h_IQR": [float(lead.quantile(.25)), float(lead.quantile(.75))],
        "alerted_at_least_6h_before_pct_of_septic": round(100 * (lead >= 6).sum() / n_sep, 1),
        "alerted_within_12h_before_pct_of_septic": round(100 * ((lead >= 0) & (lead <= 12)).sum() / n_sep, 1),
    }
    (ROOT / "results/false_alarms.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print(json.dumps(res, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
