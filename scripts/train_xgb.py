"""XGBoost (hist) on the same features and protocol as train_lgbm.py, for ensemble diversity.

5-fold patient-grouped CV on A (early stopping on AUPRC) -> out-of-fold scores; final model on all A
with the mean best iteration -> scores for B. Saves oof_A.parquet and predictions_B.parquet.
Settings mirror the tuned LightGBM (depth 8, strong column subsampling, row subsampling, L2, mild
class weight). 2 threads.

Usage: python -I scripts/train_xgb.py <features_parquet> <out_dir>
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupKFold

ID = ["patient_id", "set", "hour", "SepsisLabel"]
PARAMS = dict(objective="binary:logistic", eval_metric="aucpr", tree_method="hist", eta=0.05, max_depth=8,
              min_child_weight=20, subsample=0.55, colsample_bytree=0.3, reg_lambda=5.0, reg_alpha=0.2,
              scale_pos_weight=1.5, nthread=2, seed=42)


def main(path, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(path)
    feats = [c for c in df.columns if c not in ID]
    A, B = df[df.set == "A"].reset_index(drop=True), df[df.set == "B"].reset_index(drop=True)
    del df
    XA, yA = A[feats].to_numpy(np.float32), A.SepsisLabel.to_numpy()
    oof, iters = np.zeros(len(A)), []
    for k, (tr, va) in enumerate(GroupKFold(5).split(XA, groups=A.patient_id)):
        dtr, dva = xgb.DMatrix(XA[tr], yA[tr]), xgb.DMatrix(XA[va], yA[va])
        m = xgb.train(PARAMS, dtr, 3000, evals=[(dva, "va")], early_stopping_rounds=100, verbose_eval=False)
        oof[va] = m.predict(dva, iteration_range=(0, m.best_iteration + 1))
        iters.append(m.best_iteration + 1)
        print(f"fold {k}: iters={iters[-1]} AUPRC={average_precision_score(yA[va], oof[va]):.4f}", flush=True)
    final = xgb.train(PARAMS, xgb.DMatrix(XA, yA), int(np.mean(iters)))
    pB = final.predict(xgb.DMatrix(B[feats].to_numpy(np.float32)))
    for d, s, f in [(A, oof, "oof_A.parquet"), (B, pB, "predictions_B.parquet")]:
        pd.DataFrame({"patient_id": d.patient_id, "hour": d.hour, "SepsisLabel": d.SepsisLabel,
                      "risk": s.astype("float32")}).to_parquet(out / f, index=False)
    print(f"CV-A AUROC={roc_auc_score(yA, oof):.4f} AUPRC={average_precision_score(yA, oof):.4f}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
