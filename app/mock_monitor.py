"""Mock bedside monitor / ward nurse: replays held-out hospital B patients (PhysioNet 2019 set B,
never used in training) into the edge gateway, hour by hour, in accelerated time.

  icu  : HL7 v2 ADT^A01 at admission, then one ORU^R01 per hour over MLLP (like a monitor/eGateway)
  ward : HL7 ADT^A01 at admission; vitals every 2 h and labs at most once per 72 h POSTed to the
         gateway's nurse-entry API (doctors: ward vitals every 2 h, lab results take ~3 days)

Usage: .venv/bin/python -m app.mock_monitor [--mode icu|ward] [--speed 2] [--patients p1,p2|demo|N]
                                            [--host 127.0.0.1] [--mllp-port 2575] [--http-port 8000]
--speed = real seconds per simulated hour. Default patients: the 8 patients of the demo dashboard.
"""
import argparse
import json
import random
import socket
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import hl7
from .codes import LABS, VITALS

ROOT = Path(__file__).resolve().parents[1]
BASE = datetime(2026, 12, 7, 8, 0, 0)


class MLLPClient:
    def __init__(self, host, port):
        self.s = socket.create_connection((host, port))
        self.n = 0

    def send(self, msg: str) -> str:
        self.s.sendall(hl7.frame(msg))
        buf = b""
        while hl7.EB + hl7.CR not in buf:
            buf += self.s.recv(65536)
        reply = buf.split(hl7.SB, 1)[-1].split(hl7.EB)[0].decode()
        if "MSA|AA" not in reply:
            print("NACK:", reply.replace("\r", " | "))
        return reply

    def ctrl(self):
        self.n += 1
        return f"{self.n:08d}"


def f32(x) -> float:
    """shortest decimal of the stored float32 value (what a monitor would display)"""
    return float(str(np.float32(x)))


def post(url, payload):
    req = urllib.request.Request(url, json.dumps(payload, default=str).encode(), {"Content-Type": "application/json"})
    urllib.request.urlopen(req).read()


def pick(arg: str, df: pd.DataFrame) -> list[str]:
    if arg.startswith("demo"):   # "demo" = the 8 dashboard patients, "demo:0:4" = a slice of them
        ids = [p["source_id"] for p in json.load(open(ROOT / "demo" / "demo_data.json"))["patients"]]
        lo, hi = (int(x) for x in arg.split(":")[1:3]) if ":" in arg else (0, len(ids))
        return ids[lo:hi]
    if arg.isdigit():
        b = df[df.set == "B"].patient_id.unique()
        return list(np.random.default_rng(0).choice(b, int(arg), replace=False))
    return arg.split(",")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["icu", "ward"], default="icu")
    ap.add_argument("--speed", type=float, default=2.0)
    ap.add_argument("--patients", default="demo")
    ap.add_argument("--max-hours", type=int, default=None)
    ap.add_argument("--skip-prob", type=float, default=0.0, help="ward: chance a nurse round is missed")
    ap.add_argument("--bed-offset", type=int, default=0, help="first bed number - 1 (run ICU and ward mocks side by side)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--mllp-port", type=int, default=2575)
    ap.add_argument("--http-port", type=int, default=8000)
    a = ap.parse_args()

    cols = ["patient_id", "set", "hour", "ICULOS", "HospAdmTime", "Age", "Gender", *VITALS, *LABS]
    df = pd.read_parquet(ROOT / "data" / "physionet2019.parquet", columns=cols)
    pids = pick(a.patients, df)
    df = df[df.patient_id.isin(pids)].sort_values(["patient_id", "hour"])
    unit = "ICU" if a.mode == "icu" else "WARD"
    mllp = MLLPClient(a.host, a.mllp_port)
    api = f"http://{a.host}:{a.http_port}/api/observations"
    rnd = random.Random(0)

    for bed, pid in enumerate(pids, a.bed_offset + 1):
        r = df[df.patient_id == pid].iloc[0]
        unit_admit = BASE - timedelta(hours=float(r.ICULOS))          # so that hour 0 has the record's ICULOS
        hosp = None if pd.isna(r.HospAdmTime) else unit_admit + timedelta(seconds=round(float(r.HospAdmTime) * 3600))
        mllp.send(hl7.build_adt(mllp.ctrl(), pid, f"BED{bed:02d}", "M" if r.Gender == 1 else "F", unit_admit, hosp,
                                f32(r.Age), BASE, unit=unit))
    beds = {pid: f"BED{i:02d}" for i, pid in enumerate(pids, a.bed_offset + 1)}
    last_lab_block = {}
    last = df.groupby("patient_id").hour.max()
    hmax = int(df.hour.max()) if a.max_hours is None else a.max_hours
    print(f"replaying {len(pids)} patients, {hmax + 1} h, mode={a.mode}, {a.speed}s per hour")
    for h in range(hmax + 1):
        t0 = time.time()
        rows = df[df.hour == h]
        for _, r in rows.iterrows():
            when = BASE + timedelta(hours=h)
            vit = {k: f32(r[k]) for k in VITALS if not pd.isna(r[k])}
            lab = {k: f32(r[k]) for k in LABS if not pd.isna(r[k])}
            if a.mode == "icu":
                mllp.send(hl7.build_oru(mllp.ctrl(), r.patient_id, beds[r.patient_id], when, {**vit, **lab}, unit=unit))
                continue
            # ward: lab system reports at most the first result of each 72 h block
            block = h // 72
            lab = {k: v for k, v in lab.items() if last_lab_block.get((r.patient_id, k)) != block}
            for k in lab:
                last_lab_block[(r.patient_id, k)] = block
            if h % 2 != 0 or rnd.random() < a.skip_prob:
                vit = {}
            if vit:
                post(api, {"pid": r.patient_id, "when": when + timedelta(minutes=5), "bed": beds[r.patient_id],
                           "values": vit, "source": "nurse"})
            if lab:
                post(api, {"pid": r.patient_id, "when": when + timedelta(minutes=10), "values": lab, "source": "lab"})
        for pid in df[df.hour == h].patient_id[lambda x: x.isin(last[last == h].index)]:   # record ends -> discharge
            mllp.send(hl7.build_discharge(mllp.ctrl(), pid, beds[pid], BASE + timedelta(hours=h, minutes=30), unit=unit))
        print(f"\rhour {h:4d}  patients this hour: {len(rows):2d}", end="", flush=True)
        time.sleep(max(0.0, a.speed - (time.time() - t0)))
    print("\ndone")


if __name__ == "__main__":
    main()
