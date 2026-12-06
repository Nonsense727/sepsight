"""Final one-time report on B-test (odd ids of hospital B), all hours and clean hours (ICULOS <= 60).

For every candidate: AUROC, AUPRC, AUPRC/prevalence, utility and the 'budget' alert policy
(threshold chosen on A). For the chosen final model: patient-level bootstrap 95% CIs (resampling
patients, 200 draws) for AUROC/AUPRC and for its difference against each comparator.

Usage: python -I scripts/final_report.py <out_json> final=<models> name=<models> [...]
       the first spec is the final model; others are comparators.
"""
import importlib.util
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

_s = importlib.util.spec_from_file_location("es", Path(__file__).with_name("eval_suite.py"))
es = importlib.util.module_from_spec(_s)
_s.loader.exec_module(es)
N_BOOT = 200


def test_half(models, clean):
    es.MAX_ICULOS = 60.0 if clean else float("inf")
    A = es.combined(models, "oof_A.parquet")
    B = es.combined(models, "predictions_B.parquet")
    S = B[B.patient_id.str[1:].astype(int) % 2 == 1].reset_index(drop=True)
    S["new_pid"] = S.patient_id.ne(S.patient_id.shift()).to_numpy()
    return A, S


def boot(final, others, rng):
    pids = final.patient_id.unique()
    idx = final.groupby("patient_id").indices
    out = {"final": {"AUROC": [], "AUPRC": []}, **{k: {"dAUROC": [], "dAUPRC": []} for k in others}}
    for _ in range(N_BOOT):
        r = np.concatenate([idx[p] for p in rng.choice(pids, len(pids), replace=True)])
        y, pf = final.SepsisLabel.to_numpy()[r], final.risk.to_numpy()[r]
        au, ap = roc_auc_score(y, pf), average_precision_score(y, pf)
        out["final"]["AUROC"].append(au)
        out["final"]["AUPRC"].append(ap)
        for k, o in others.items():
            po = o.risk.to_numpy()[r]
            out[k]["dAUROC"].append(au - roc_auc_score(y, po))
            out[k]["dAUPRC"].append(ap - average_precision_score(y, po))
    ci = lambda v: [round(float(np.percentile(v, 2.5)), 4), round(float(np.percentile(v, 97.5)), 4)]
    return {k: {m: ci(v) for m, v in d.items()} for k, d in out.items()}


def main(out_json, specs):
    res = {}
    for clean in (False, True):
        tag = "clean_hours_ICULOS_le60" if clean else "all_hours"
        res[tag] = {"models": {}}
        frames = {}
        for spec in specs:
            name, models = spec.split("=")
            A, S = test_half(models.split("+"), clean)
            thr = es.choose(A)["budget"]
            thr_u = es.choose(A)["utility"]
            ap = average_precision_score(S.SepsisLabel, S.risk)
            res[tag]["models"][name] = {
                "models": models, "AUROC": round(roc_auc_score(S.SepsisLabel, S.risk), 4), "AUPRC": round(ap, 4),
                "AUPRC_x_prev": round(ap / S.SepsisLabel.mean(), 2),
                "utility": round(es.tl.normalized_utility(S.hour.to_numpy(), S.ts.to_numpy(), S.risk.to_numpy() >= thr_u), 4),
                "budget_policy": es.policy_metrics(S, thr)}
            frames[name] = S
            print(tag, name, {k: v for k, v in res[tag]["models"][name].items() if k != "budget_policy"}, flush=True)
        names = list(frames)
        res[tag]["bootstrap_95CI"] = boot(frames[names[0]], {n: frames[n] for n in names[1:]}, np.random.default_rng(0))
        print(tag, "bootstrap", json.dumps(res[tag]["bootstrap_95CI"]), flush=True)
    Path(out_json).write_text(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
