"""Score saved B predictions on two fixed halves of set B.

B-dev  = patients with an even numeric id  -> used to choose between model variants
B-test = patients with an odd numeric id   -> reported once for the final model only
Threshold for utility = the one stored in metrics.json (chosen on A).

Usage: python -I scripts/eval_split.py <model_dir> [<model_dir> ...]
"""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

_spec = importlib.util.spec_from_file_location("tl", Path(__file__).with_name("train_lgbm.py"))
tl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tl)


def scores(d: pd.DataFrame, thr: float) -> dict:
    ts = tl.t_sepsis_per_row(d)
    return {"AUROC": round(float(roc_auc_score(d.SepsisLabel, d.risk)), 4),
            "AUPRC": round(float(average_precision_score(d.SepsisLabel, d.risk)), 4),
            "utility": round(tl.normalized_utility(d.hour.to_numpy(), ts, d.risk.to_numpy() >= thr), 4)}


def split(pred: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    even = pred.patient_id.str[1:].astype(int) % 2 == 0
    return pred[even].reset_index(drop=True), pred[~even].reset_index(drop=True)


if __name__ == "__main__":
    for md in sys.argv[1:]:
        md = Path(md)
        thr = json.loads((md / "metrics.json").read_text())["models"][0]["threshold"]
        dev, test = split(pd.read_parquet(md / "predictions_B.parquet"))
        print(f"{md.name:22s} B-dev {scores(dev, thr)}")
