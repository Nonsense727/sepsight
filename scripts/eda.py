"""Exploratory analysis of the PhysioNet 2019 sepsis dataset.

Usage: python -I scripts/eda.py <parquet> <out_dir>
Writes eda_results.json, missingness.csv and vitals_by_label.csv to out_dir.
"""
import json
import sys
from pathlib import Path

import pandas as pd

VITALS = ["HR", "O2Sat", "Temp", "SBP", "MAP", "DBP", "Resp", "EtCO2"]
LABS = ["BaseExcess", "HCO3", "FiO2", "pH", "PaCO2", "SaO2", "AST", "BUN", "Alkalinephos",
        "Calcium", "Chloride", "Creatinine", "Bilirubin_direct", "Glucose", "Lactate",
        "Magnesium", "Phosphate", "Potassium", "Bilirubin_total", "TroponinI", "Hct", "Hgb",
        "PTT", "WBC", "Fibrinogen", "Platelets"]
DEMO = ["Age", "Gender", "Unit1", "Unit2", "HospAdmTime", "ICULOS"]


def q(s: pd.Series) -> dict:
    return {k: round(float(v), 2) for k, v in
            zip(["p5", "p25", "median", "p75", "p95"], s.quantile([.05, .25, .5, .75, .95]))}


def hypotension_episodes(df: pd.DataFrame, thr: float = 65, min_hours: int = 2) -> pd.DataFrame:
    """First hour of >= min_hours consecutive observed MAP < thr, per patient (raw values, no fill)."""
    low = (df["MAP"] < thr).astype(int)  # NaN -> False, so gaps break a run
    run_id = (low != low.groupby(df["patient_id"]).shift()).cumsum()
    run_len = low.groupby([df["patient_id"], run_id]).transform("sum")
    qualifying = df[(low == 1) & (run_len >= min_hours)]
    return qualifying.groupby("patient_id")["hour"].min().rename("first_hypo_hour").to_frame()


def main(path: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(path)
    res: dict = {}

    pat = df.groupby("patient_id").agg(set=("set", "first"), los=("hour", "size"),
                                       septic=("SepsisLabel", "max"))
    first_pos = df[df.SepsisLabel == 1].groupby("patient_id")["hour"].min()
    pat["first_label_hour"] = first_pos

    res["rows_total"] = int(len(df))
    res["patients"] = {}
    for s, g in [("all", pat), ("A", pat[pat.set == "A"]), ("B", pat[pat.set == "B"])]:
        rows = df if s == "all" else df[df.set == s]
        res["patients"][s] = {
            "n": int(len(g)),
            "septic": int(g.septic.sum()),
            "septic_pct": round(100 * g.septic.mean(), 2),
            "positive_rows_pct": round(100 * rows.SepsisLabel.mean(), 2),
            "los_hours": q(g.los),
        }

    sp = pat[pat.septic == 1]
    res["septic_first_label_hour"] = q(sp.first_label_hour)
    res["septic_label_from_hour0"] = int((sp.first_label_hour == 0).sum())
    res["septic_label_within_first_6h"] = int((sp.first_label_hour < 6).sum())

    miss = pd.DataFrame({
        "group": ["vital"] * len(VITALS) + ["lab"] * len(LABS) + ["demo"] * len(DEMO),
        "missing_pct_all": [round(100 * df[c].isna().mean(), 2) for c in VITALS + LABS + DEMO],
        "missing_pct_A": [round(100 * df.loc[df.set == "A", c].isna().mean(), 2) for c in VITALS + LABS + DEMO],
        "missing_pct_B": [round(100 * df.loc[df.set == "B", c].isna().mean(), 2) for c in VITALS + LABS + DEMO],
        "patients_never_measured_pct": [round(100 * df[c].isna().groupby(df.patient_id).all().mean(), 2)
                                        for c in VITALS + LABS + DEMO],
    }, index=VITALS + LABS + DEMO).sort_values("missing_pct_all")
    miss.to_csv(out / "missingness.csv")
    res["missing_overall_pct"] = {
        "vitals": round(100 * df[VITALS].isna().mean().mean(), 2),
        "vitals_no_EtCO2": round(100 * df[VITALS[:-1]].isna().mean().mean(), 2),
        "labs": round(100 * df[LABS].isna().mean().mean(), 2),
    }

    vit = df.groupby("SepsisLabel")[VITALS[:-1]].median().T
    vit.columns = ["median_label0", "median_label1"]
    vit.to_csv(out / "vitals_by_label.csv")

    hypo = hypotension_episodes(df)
    pat = pat.join(hypo)
    has = pat.first_hypo_hour.notna()
    late = pat.first_hypo_hour >= 6
    res["hypotension_proxy"] = {
        "definition": "observed MAP < 65 for >= 2 consecutive hours (raw, no fill)",
        "patients_with_episode": int(has.sum()),
        "pct": round(100 * has.mean(), 2),
        "first_episode_at_or_after_hour6": int(late.sum()),
        "first_episode_at_or_after_hour6_pct": round(100 * late.mean(), 2),
        "overlap_with_septic_patients": int((has & (pat.septic == 1)).sum()),
        "by_set_pct": {s: round(100 * pat.loc[pat.set == s, "first_hypo_hour"].notna().mean(), 2) for s in "AB"},
    }

    (out / "eda_results.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))
    print("\nMissingness (% of rows):")
    print(miss.to_string())
    print("\nMedian vitals by SepsisLabel:")
    print(vit.to_string())


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
