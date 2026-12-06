"""Optuna hyperparameter search for LightGBM.

Train on 80% of A (patient-grouped), early-stop on the other 20% of A.
Objective = AUPRC on B-dev (even patient ids of hospital B) -> rewards cross-hospital transfer.
B-test (odd ids) is never loaded here.
Datasets are binned once and reused across trials for speed.

Usage: python -I scripts/tune_lgbm.py <features_parquet> <out_dir> <timeout_minutes> [drop_list_file]
"""
import json
import os
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
import optuna
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupShuffleSplit

ID_COLS = ["patient_id", "set", "hour", "SepsisLabel"]


def main(path: str, out: str, minutes: str, drop_file: str | None = None) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    drop = set(Path(drop_file).read_text().split(",")) if drop_file else set()
    df = pd.read_parquet(path)
    A = df[df.set == "A"].reset_index(drop=True)
    Bd = df[(df.set == "B") & (df.patient_id.str[1:].astype(int) % 2 == 0)].reset_index(drop=True)
    del df
    max_icu = float(os.environ.get("MAX_ICULOS", "inf"))
    if np.isfinite(max_icu):  # objective on "clean hours" only (raw ICULOS <= max_icu)
        raw = pd.read_parquet("data/physionet2019.parquet", columns=["patient_id", "hour", "ICULOS"])
        Bd = Bd.merge(raw, on=["patient_id", "hour"], how="left", suffixes=("", "_raw"))
        col = "ICULOS_raw" if "ICULOS_raw" in Bd.columns else "ICULOS"
        Bd = Bd[Bd[col] <= max_icu].drop(columns=[c for c in ["ICULOS_raw"] if c in Bd.columns]).reset_index(drop=True)
        print(f"B-dev objective restricted to raw ICULOS <= {max_icu:g}: {len(Bd):,} rows", flush=True)
    feats = [c for c in A.columns if c not in ID_COLS and c not in drop]
    Xbd, ybd = Bd[feats].to_numpy(np.float32), Bd.SepsisLabel.to_numpy()
    del Bd
    X = A[feats].to_numpy(np.float32)
    y = A.SepsisLabel.to_numpy()
    tr, va = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=0).split(X, groups=A.patient_id))
    ds_params = {"feature_pre_filter": False, "verbose": -1}
    dtr = lgb.Dataset(X[tr], y[tr], feature_name=feats, params=ds_params, free_raw_data=False).construct()
    dva = lgb.Dataset(X[va], y[va], reference=dtr, params=ds_params, free_raw_data=False).construct()
    Xva, yva = X[va], y[va]
    ratio = (1 - y[tr].mean()) / y[tr].mean()

    def objective(trial: optuna.Trial) -> float:
        p = {
            "objective": "binary", "metric": "average_precision", "verbose": -1,
            "num_threads": int(os.environ.get("LGB_THREADS", "2")),
            "learning_rate": 0.05, "seed": 42, "bagging_freq": 1,
            "num_leaves": trial.suggest_int("num_leaves", 15, 255, log=True),
            "min_data_in_leaf": trial.suggest_int("min_data_in_leaf", 20, 2000, log=True),
            "feature_fraction": trial.suggest_float("feature_fraction", 0.2, 1.0),
            "bagging_fraction": trial.suggest_float("bagging_fraction", 0.5, 1.0),
            "lambda_l1": trial.suggest_float("lambda_l1", 1e-3, 10, log=True),
            "lambda_l2": trial.suggest_float("lambda_l2", 1e-3, 10, log=True),
            "max_depth": trial.suggest_categorical("max_depth", [-1, 6, 8, 12]),
            "scale_pos_weight": ratio * trial.suggest_float("spw_frac", 0.02, 1.0, log=True),
        }
        m = lgb.train(p, dtr, 3000, valid_sets=[dva], callbacks=[lgb.early_stopping(100, verbose=False)])
        pa = m.predict(Xva, num_iteration=m.best_iteration)
        pb = m.predict(Xbd, num_iteration=m.best_iteration)
        trial.set_user_attr("best_iter", m.best_iteration)
        trial.set_user_attr("A_val_auprc", float(average_precision_score(yva, pa)))
        trial.set_user_attr("Bdev_auroc", float(roc_auc_score(ybd, pb)))
        ap = float(average_precision_score(ybd, pb))
        print(f"trial {trial.number}: Bdev AUPRC={ap:.4f} AUROC={trial.user_attrs['Bdev_auroc']:.4f} "
              f"| A-val AUPRC={trial.user_attrs['A_val_auprc']:.4f} iters={m.best_iteration} {trial.params}", flush=True)
        return ap

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=0))
    study.enqueue_trial({"num_leaves": 63, "min_data_in_leaf": 200, "feature_fraction": 0.8, "bagging_fraction": 0.8,
                         "lambda_l1": 1e-3, "lambda_l2": 1.0, "max_depth": -1, "spw_frac": 1.0})  # current default
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    study.optimize(objective, timeout=float(minutes) * 60)
    best = dict(study.best_params)
    spw_frac = best.pop("spw_frac")
    best["scale_pos_weight"] = ratio * spw_frac
    (out / "best_params.json").write_text(json.dumps(best, indent=2))
    study.trials_dataframe().to_csv(out / "trials.csv", index=False)
    print(f"\nbest AUPRC={study.best_value:.4f} after {len(study.trials)} trials (default trial 0: {study.trials[0].value:.4f})")
    print(json.dumps(best, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:5])
