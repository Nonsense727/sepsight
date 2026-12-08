"""Training/serving parity: risks computed live by the gateway (after HL7 / nurse-API replay)
must equal the offline predictions of the same model on the same patients.

  icu  : compare with offline scores on data/features_v1_cap48.parquet (all hours)
  ward : compare with offline scores on data/features_ward2h_cap48.parquet (hours with a nurse entry)
Usage: .venv/bin/python -I -m app.test_parity <icu|ward> [http://127.0.0.1:8000]
"""
import json
import sys
import urllib.request

import lightgbm as lgb
import numpy as np
import pandas as pd

mode = sys.argv[1]
base = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8000"
get = lambda u: json.load(urllib.request.urlopen(base + u))
live = pd.DataFrame([{"patient_id": p["pid"], "hour": s["hour"], "live": s["risk"]}
                     for p in get("/api/patients?include_discharged=true")["patients"] for s in get(f"/api/patients/{p['pid']}")["scores"]])
dirs = ["results/model_cap48_t103", "results/model_cap48_t102"]
from app.edge.engine import ICULOS_FIX   # same ICULOS handling as the gateway

bs = [lgb.Booster(model_file=f"{d}/lgbm_v0.txt") for d in dirs]
f = pd.read_parquet("data/features_v1_cap48.parquet" if mode == "icu" else "data/features_ward2h_cap48.parquet",
                    filters=[("patient_id", "in", sorted(live.patient_id.unique()))])
Xf = f[bs[0].feature_name()].astype("float32")
if ICULOS_FIX is not None:
    Xf["ICULOS"] = np.float32(ICULOS_FIX)
X = Xf.to_numpy(np.float32)
off = f[["patient_id", "hour"]].assign(offline=np.mean([b.predict(X) for b in bs], axis=0))
m = live.merge(off, on=["patient_id", "hour"], how="left")
d = (m.live - m.offline).abs()
print(f"{mode}: {len(m)} live scores, {m.offline.isna().sum()} without offline match, "
      f"max |diff| = {d.max():.2e}, mean = {d.mean():.2e}")
print("PASS" if d.max() < 1e-4 and m.offline.notna().all() else "FAIL")
if d.max() >= 1e-4:
    print(m.assign(diff=d).sort_values("diff", ascending=False).head(10).to_string(index=False))
