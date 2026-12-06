"""Export a small set of set-B patients (held-out hospital) for the replay demo.

For each patient: hourly vitals/labs (raw, with gaps), model risk, the true sepsis onset
(t_sepsis = first label hour + 6, revealed only in the demo's "truth" view), and the top-3
per-hour drivers from LightGBM's built-in SHAP values (pred_contrib=True).

Mix chosen honestly: 4 septic detected in the 12 h window, 1 septic missed,
2 non-septic without alerts, 1 non-septic false alarm.

Usage: python -I scripts/build_demo_data.py <model_dir> <features_parquet> <raw_parquet> <threshold> <out_json>
       [--picks-from other_demo.json] [--keep-every K] [--lab-every L] [--model-name ...]
--picks-from reuses the same patients as another export (for an ICU vs ward comparison).
--keep-every / --lab-every hide raw values the simulated ward would not have measured.
"""
import argparse
import json

import lightgbm as lgb
import numpy as np
import pandas as pd

VITALS = ["HR", "MAP", "SBP", "Resp", "Temp", "O2Sat"]
LABS = ["WBC", "Lactate", "Creatinine", "Platelets"]
ID_COLS = ["patient_id", "set", "hour", "SepsisLabel"]


def main(model_dir, feat_path, raw_path, thr, out, picks_from=None, keep_every=None,
         lab_every=None, model_name="LightGBM v1 (амин үзүүлэлт + лаборатори)"):
    thr = float(thr)
    dirs = model_dir.split(",")  # several LightGBM model dirs -> ensemble (mean risk, mean SHAP)
    preds = [pd.read_parquet(f"{d}/predictions_B.parquet").sort_values(["patient_id", "hour"]).reset_index(drop=True)
             for d in dirs]
    pred = preds[0].copy()
    pred["risk"] = np.mean([p.risk.to_numpy() for p in preds], axis=0)
    first = pred[pred.SepsisLabel == 1].groupby("patient_id").hour.min() + 6
    pred["ts"] = pred.patient_id.map(first)
    g = pred.groupby("patient_id")
    info = pd.DataFrame({"n": g.size(), "ts": g.ts.first(), "alert_any": g.risk.max() >= thr})
    win = pred[(pred.risk >= thr) & (pred.hour >= pred.ts - 12) & (pred.hour <= pred.ts)].patient_id.unique()
    info["in_win"] = info.index.isin(win)
    rng = 7
    sep = info[info.ts.notna() & (info.ts >= 18) & (info.n >= 30)]
    non = info[info.ts.isna() & (info.n >= 36) & (info.n <= 72)]
    picks = (list(sep[sep.in_win].sample(4, random_state=rng).index)
             + list(sep[~sep.alert_any].sample(1, random_state=rng).index)
             + list(non[~non.alert_any].sample(2, random_state=rng).index)
             + list(non[non.alert_any].sample(1, random_state=rng).index))
    if picks_from:
        with open(picks_from) as f:
            picks = [p["source_id"] for p in json.load(f)["patients"]]

    feats = pd.read_parquet(feat_path)
    feats = feats[feats.patient_id.isin(picks)].sort_values(["patient_id", "hour"])
    cols = [c for c in feats.columns if c not in ID_COLS]
    boosters = [lgb.Booster(model_file=f"{d}/lgbm_v0.txt") for d in dirs]
    fn = boosters[0].feature_name()
    Xp = feats[fn].to_numpy(np.float32)
    contrib = np.mean([b.predict(Xp, pred_contrib=True)[:, :-1] for b in boosters], axis=0)
    risk = np.mean([b.predict(Xp) for b in boosters], axis=0)
    names = np.array(fn)
    raw = pd.read_parquet(raw_path, columns=["patient_id", "hour", *VITALS, *LABS, "Age", "Gender"])
    raw = raw[raw.patient_id.isin(picks)].sort_values(["patient_id", "hour"])
    if keep_every:
        raw.loc[raw.hour % keep_every != 0, VITALS] = np.nan
    if lab_every:
        for lab in LABS:
            m = raw[lab].notna()
            first = m.astype(int).groupby([raw.patient_id, raw.hour // lab_every]).cumsum() == 1
            raw.loc[~(m & first), lab] = np.nan

    patients = []
    for i, pid in enumerate(picks):
        m = (feats.patient_id == pid).to_numpy()
        r = raw[raw.patient_id == pid]
        c = contrib[m]
        top = []
        for row in c:
            idx = np.argsort(-np.abs(row))[:3]
            top.append([[names[j], round(float(row[j]), 3)] for j in idx])
        def clean(s):
            return [None if pd.isna(v) else round(float(v), 2) for v in s]
        patients.append({
            "id": f"Өвчтөн {i + 1}", "source_id": pid,
            "age": int(r.Age.iloc[0]), "sex": "Эр" if r.Gender.iloc[0] == 1 else "Эм",
            "hours": r.hour.tolist(),
            "vitals": {v: clean(r[v]) for v in VITALS},
            "labs": {v: clean(r[v]) for v in LABS},
            "risk": [round(float(x), 4) for x in risk[m]],
            "drivers": top,
            "onset_hour": None if pd.isna(info.ts[pid]) else int(info.ts[pid]),
        })
    meta = {"threshold": thr, "refractory_h": 12, "model": model_name,
            "source": "PhysioNet/CinC Challenge 2019, B бүлэг (сургалтад ороогүй эмнэлэг), CC BY 4.0"}
    with open(out, "w") as f:
        json.dump({"meta": meta, "patients": patients}, f, ensure_ascii=False)
    print(f"wrote {out}: {len(patients)} patients, {sum(len(p['hours']) for p in patients)} hours")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for a in ["model_dir", "feat_path", "raw_path", "thr", "out"]:
        ap.add_argument(a)
    ap.add_argument("--picks-from")
    ap.add_argument("--keep-every", type=int)
    ap.add_argument("--lab-every", type=int)
    ap.add_argument("--model-name", default="LightGBM v1 (амин үзүүлэлт + лаборатори)")
    a = ap.parse_args()
    main(a.model_dir, a.feat_path, a.raw_path, a.thr, a.out, a.picks_from, a.keep_every,
         a.lab_every, a.model_name)
