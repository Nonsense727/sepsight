"""Convert the eICU-CRD demo to hourly vitals in PhysioNet 2019 column format and analyze it.

Sources per variable (hourly median; first available source wins):
  HR, O2Sat, Resp, Temp : vitalPeriodic (5-min medians) -> nurseCharting
  SBP, DBP, MAP         : vitalPeriodic invasive (systemic*) -> vitalAperiodic non-invasive
                          -> nurseCharting (Invasive BP, then Non-Invasive BP)

Usage: python -I scripts/eicu_eda.py <raw_dir> <out_parquet> <out_dir>
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

VITALS = ["HR", "O2Sat", "Temp", "SBP", "MAP", "DBP", "Resp"]
VASO = "norepi|levophed|vasopressin|phenyleph|neo-syn|epineph|dopamine"
RANGES = {"HR": (20, 250), "O2Sat": (50, 100), "Temp": (30, 43), "SBP": (40, 260),
          "MAP": (20, 200), "DBP": (10, 180), "Resp": (3, 70)}


def hourly(df: pd.DataFrame, offset_col: str, cols: dict[str, str]) -> pd.DataFrame:
    d = df[["patientunitstayid", offset_col, *cols]].rename(columns=cols)
    d = d[d[offset_col] >= 0]
    d["hour"] = (d[offset_col] // 60).astype(int)
    return d.drop(columns=offset_col).groupby(["patientunitstayid", "hour"]).median()


def nurse(raw: Path) -> pd.DataFrame:
    n = pd.read_csv(raw / "nurseCharting.csv.gz", usecols=[
        "patientunitstayid", "nursingchartoffset", "nursingchartcelltypevalname", "nursingchartvalue"])
    names = {"Heart Rate": "HR", "O2 Saturation": "O2Sat", "Respiratory Rate": "Resp",
             "Temperature (C)": "Temp",
             "Invasive BP Systolic": "SBP_i", "Invasive BP Diastolic": "DBP_i", "Invasive BP Mean": "MAP_i",
             "Non-Invasive BP Systolic": "SBP_n", "Non-Invasive BP Diastolic": "DBP_n", "Non-Invasive BP Mean": "MAP_n"}
    n = n[n.nursingchartcelltypevalname.isin(names)].copy()
    n["var"] = n.nursingchartcelltypevalname.map(names)
    n["val"] = pd.to_numeric(n.nursingchartvalue, errors="coerce")
    n = n[n.nursingchartoffset >= 0]
    n["hour"] = (n.nursingchartoffset // 60).astype(int)
    return n.pivot_table(index=["patientunitstayid", "hour"], columns="var", values="val", aggfunc="median")


def hypotension_episodes(df: pd.DataFrame, thr: float = 65, min_hours: int = 2) -> pd.Series:
    """Same rule as scripts/eda.py: first hour of >= min_hours consecutive observed MAP < thr."""
    df = df.sort_values(["patient_id", "hour"])
    low = (df["MAP"] < thr).astype(int)
    # a gap in hours also breaks a run
    gap = df["hour"].diff().ne(1) | df["patient_id"].ne(df["patient_id"].shift())
    run_id = ((low != low.shift()) | gap).cumsum()
    run_len = low.groupby(run_id).transform("sum")
    q = df[(low == 1) & (run_len >= min_hours)]
    return q.groupby("patient_id")["hour"].min()


def main(raw: Path, out_parquet: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    res: dict = {}
    pat = pd.read_csv(raw / "patient.csv.gz")
    res["stays"] = int(len(pat))
    res["unique_patients"] = int(pat.uniquepid.nunique())
    res["hospitals"] = int(pat.hospitalid.nunique())
    res["unit_types"] = pat.unittype.value_counts().to_dict()
    res["unit_los_hours"] = {k: round(float(v) / 60, 1) for k, v in
                             zip(["p25", "median", "p75"], pat.unitdischargeoffset.quantile([.25, .5, .75]))}

    vp = pd.read_csv(raw / "vitalPeriodic.csv.gz")
    gaps = vp.sort_values(["patientunitstayid", "observationoffset"]).groupby("patientunitstayid").observationoffset.diff()
    res["vitalPeriodic"] = {
        "rows": int(len(vp)),
        "stays_with_data": int(vp.patientunitstayid.nunique()),
        "interval_minutes": {k: float(v) for k, v in zip(["p25", "median", "p75"], gaps.quantile([.25, .5, .75]))},
        "missing_pct": {c: round(100 * vp[c].isna().mean(), 1) for c in
                        ["heartrate", "sao2", "respiration", "temperature", "systemicsystolic", "systemicmean", "systemicdiastolic"]},
    }
    va = pd.read_csv(raw / "vitalAperiodic.csv.gz")
    res["vitalAperiodic_rows"] = int(len(va))

    p = hourly(vp, "observationoffset", {"heartrate": "HR", "sao2": "O2Sat", "respiration": "Resp", "temperature": "Temp",
                                         "systemicsystolic": "SBP", "systemicdiastolic": "DBP", "systemicmean": "MAP"})
    a = hourly(va, "observationoffset", {"noninvasivesystolic": "SBP", "noninvasivediastolic": "DBP", "noninvasivemean": "MAP"})
    n = nurse(raw)
    nn = pd.DataFrame(index=n.index)
    for v in ["HR", "O2Sat", "Resp", "Temp"]:
        nn[v] = n.get(v)
    for v in ["SBP", "DBP", "MAP"]:
        nn[v] = n.get(f"{v}_i").combine_first(n.get(f"{v}_n"))

    h = p.combine_first(a).combine_first(nn)  # priority: periodic > aperiodic > nurse
    h = h.reindex(columns=VITALS)
    for v, (lo, hi) in RANGES.items():
        h[v] = h[v].where(h[v].between(lo, hi))
    h = h.reset_index().rename(columns={"patientunitstayid": "patient_id"})
    # keep hours within the unit stay
    los = pat.set_index("patientunitstayid").unitdischargeoffset // 60
    h = h[h.hour <= h.patient_id.map(los)]
    # fill hour gaps so each stay has one row per hour (like PhysioNet)
    full = [pd.DataFrame({"patient_id": pid, "hour": np.arange(0, g.hour.max() + 1)}) for pid, g in h.groupby("patient_id")]
    h = pd.concat(full).merge(h, on=["patient_id", "hour"], how="left")
    meta = pat.set_index("patientunitstayid")
    h["Age"] = pd.to_numeric(h.patient_id.map(meta.age).replace("> 89", "90"), errors="coerce")
    h["Gender"] = h.patient_id.map(meta.gender).map({"Male": 1, "Female": 0})
    h["ICULOS"] = h.hour + 1
    h["hospitalid"] = h.patient_id.map(meta.hospitalid)
    h["unittype"] = h.patient_id.map(meta.unittype)
    h[VITALS] = h[VITALS].astype("float32")
    h.to_parquet(out_parquet, index=False)
    res["hourly"] = {"rows": int(len(h)), "stays": int(h.patient_id.nunique()),
                     "missing_pct": {v: round(100 * h[v].isna().mean(), 1) for v in VITALS}}

    # sepsis by diagnosis text (clinician-entered problem list) and vasopressor infusions
    dx = pd.read_csv(raw / "diagnosis.csv.gz")
    sep = dx[dx.diagnosisstring.str.contains("sepsis|septic", case=False, na=False)]
    adm_sep = pat[pat.apacheadmissiondx.str.contains("sepsis", case=False, na=False)].patientunitstayid
    sep_ids = set(sep.patientunitstayid) | set(adm_sep)
    shock_dx = set(dx[dx.diagnosisstring.str.contains("septic shock", case=False, na=False)].patientunitstayid)
    inf = pd.read_csv(raw / "infusiondrug.csv.gz", usecols=["patientunitstayid", "infusionoffset", "drugname"])
    vaso = inf[inf.drugname.str.lower().str.contains(VASO, na=False)]
    vaso_first = vaso.groupby("patientunitstayid").infusionoffset.min()
    res["sepsis_labels"] = {
        "note": "eICU has no Sepsis-3 label; these are diagnosis-text and treatment proxies",
        "stays_with_sepsis_dx_or_admission_dx": len(sep_ids),
        "pct": round(100 * len(sep_ids) / len(pat), 2),
        "stays_with_septic_shock_dx": len(shock_dx),
        "stays_with_vasopressor": int(len(vaso_first)),
        "sepsis_and_vasopressor": len(sep_ids & set(vaso_first.index)),
        "first_sepsis_dx_offset_hours": {k: round(float(v) / 60, 1) for k, v in zip(
            ["p25", "median", "p75"], sep.groupby("patientunitstayid").diagnosisoffset.min().quantile([.25, .5, .75]))},
        "first_vasopressor_offset_hours": {k: round(float(v) / 60, 1) for k, v in zip(
            ["p25", "median", "p75"], vaso_first.quantile([.25, .5, .75]))},
    }

    hypo = hypotension_episodes(h)
    stays = h.patient_id.nunique()
    res["hypotension_proxy"] = {
        "definition": "hourly median MAP < 65 for >= 2 consecutive hours (same rule as PhysioNet EDA)",
        "stays_with_episode": int(len(hypo)),
        "pct": round(100 * len(hypo) / stays, 2),
        "first_episode_at_or_after_hour6": int((hypo >= 6).sum()),
        "first_episode_at_or_after_hour6_pct": round(100 * (hypo >= 6).sum() / stays, 2),
        "overlap_with_vasopressor_stays": int(len(set(hypo.index) & set(vaso_first.index))),
    }
    res["vitals_median"] = {v: round(float(h[v].median()), 1) for v in VITALS}

    (out_dir / "eicu_eda_results.json").write_text(json.dumps(res, indent=2, default=int))
    print(json.dumps(res, indent=2, default=int))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
