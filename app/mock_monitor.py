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


def schedule(df, pids, a, all_b):
    """(pid, bed, start_hour) for every stay. Without --refill all patients start at hour 0 (parity tests).
    With --refill, a bed that empties gets the next patient from a pool of other hospital-B records."""
    length = df.groupby("patient_id").hour.max().to_dict()
    stays = [(pid, a.bed_offset + i, 0) for i, pid in enumerate(pids, 1)]
    if not a.refill:
        return stays
    rng = np.random.default_rng(7)
    pool = [p for p in rng.permutation(all_b) if p not in set(pids)][a.pool_part::2]
    horizon = a.max_hours or 240
    ends = {bed: length[pid] + 1 for pid, bed, _ in stays}
    k = 0
    while k < len(pool) and min(ends.values()) < horizon:
        bed = min(ends, key=ends.get)
        start = ends[bed] + 1                                  # one hour to clean the bed
        stays.append((pool[k], bed, start))
        ends[bed] = start + length.get(pool[k], 0) + 1
        k += 1
    return stays


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["icu", "ward"], default="icu")
    ap.add_argument("--speed", type=float, default=2.0)
    ap.add_argument("--warmup", type=int, default=0, help="send the first N hours without waiting (fresh cloud start shows a trend at once)")
    ap.add_argument("--patients", default="demo")
    ap.add_argument("--max-hours", type=int, default=None)
    ap.add_argument("--skip-prob", type=float, default=0.0, help="ward: chance a nurse round is missed")
    ap.add_argument("--bed-offset", type=int, default=0, help="first bed number - 1 (run ICU and ward mocks side by side)")
    ap.add_argument("--refill", action="store_true", help="keep beds occupied: admit a new hospital-B patient when one leaves")
    ap.add_argument("--pool-part", type=int, default=0, help="0/1: which half of the refill pool (no overlap between two mocks)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--mllp-port", type=int, default=2575)
    ap.add_argument("--http-port", type=int, default=8000)
    a = ap.parse_args(argv)

    cols = ["patient_id", "set", "hour", "ICULOS", "HospAdmTime", "Age", "Gender", *VITALS, *LABS]
    # Schedule from three light columns, then load full rows only for the scheduled stays
    # (the whole table is ~120 MB in pandas; the cloud instance has 512 MB for everything).
    src = ROOT / "data" / "physionet2019.parquet"
    light = pd.read_parquet(src, columns=["patient_id", "set", "hour"])
    pids = pick(a.patients, light)
    lens = light[light.set == "B"].groupby("patient_id").hour.max()
    all_b = sorted(lens[(lens >= 24) & (lens <= 120)].index)        # refill pool: 1-5 day stays
    probe = light[light.patient_id.isin(set(pids) | set(all_b))]
    stays = schedule(probe, pids, a, all_b)
    del light, probe
    need = sorted({p for p, _, _ in stays})
    df = pd.read_parquet(src, columns=cols, filters=[("patient_id", "in", need)]).sort_values(["patient_id", "hour"])
    by_pid = {pid: g.set_index("hour") for pid, g in df.groupby("patient_id")}
    unit = "ICU" if a.mode == "icu" else "WARD"
    mllp = MLLPClient(a.host, a.mllp_port)
    api = f"http://{a.host}:{a.http_port}/api/observations"
    rnd = random.Random(0)
    last_lab_block = {}
    hmax = a.max_hours if a.max_hours is not None else max(s + int(by_pid[p].index.max()) for p, _, s in stays)
    print(f"replaying {len(stays)} stays in {len({b for _, b, _ in stays})} beds, {hmax + 1} h, mode={a.mode}, {a.speed}s per hour")
    for g in range(hmax + 1):
        t0 = time.time()
        active = 0
        for pid, bedno, start in stays:
            rec, k = by_pid[pid], g - start
            bed = f"BED{bedno:02d}"
            if k < 0 or k > rec.index.max() + 1:
                continue
            if k == rec.index.max() + 1:                                   # record ended -> discharge
                mllp.send(hl7.build_discharge(mllp.ctrl(), pid, bed, BASE + timedelta(hours=g, minutes=-30), unit=unit))
                continue
            r = rec.loc[k]
            if k == 0:                                                     # admission
                adm = BASE + timedelta(hours=start)
                unit_admit = adm - timedelta(hours=float(r.ICULOS))        # so that hour 0 has the record's ICULOS
                hosp = None if pd.isna(r.HospAdmTime) else unit_admit + timedelta(seconds=round(float(r.HospAdmTime) * 3600))
                mllp.send(hl7.build_adt(mllp.ctrl(), pid, bed, "M" if r.Gender == 1 else "F", unit_admit, hosp,
                                        f32(r.Age), adm, unit=unit))
            active += 1
            when = BASE + timedelta(hours=g)
            vit = {c: f32(r[c]) for c in VITALS if not pd.isna(r[c])}
            lab = {c: f32(r[c]) for c in LABS if not pd.isna(r[c])}
            if a.mode == "icu":
                mllp.send(hl7.build_oru(mllp.ctrl(), pid, bed, when, {**vit, **lab}, unit=unit))
                continue
            # ward: lab system reports at most the first result of each 72 h block; nurses measure every 2 h
            block = k // 72
            lab = {c: v for c, v in lab.items() if last_lab_block.get((pid, c)) != block}
            for c in lab:
                last_lab_block[(pid, c)] = block
            if k % 2 != 0 or rnd.random() < a.skip_prob:
                vit = {}
            if vit:
                post(api, {"pid": pid, "when": when + timedelta(minutes=5), "bed": bed, "values": vit, "source": "nurse"})
            if lab:
                post(api, {"pid": pid, "when": when + timedelta(minutes=10), "values": lab, "source": "lab"})
        print(f"\rhour {g:4d}  occupied beds: {active:2d}", end="", flush=True)
        if g >= a.warmup:                                      # first --warmup hours are sent at once
            time.sleep(max(0.0, a.speed - (time.time() - t0)))
    print("\ndone")


if __name__ == "__main__":
    main()
