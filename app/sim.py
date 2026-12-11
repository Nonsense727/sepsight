"""Patient simulator: the nurse picks hospital-B patients and the simulator replays them into the gateway.

It replaces the fixed mock-monitor schedule for the demo. It still talks to the gateway the way real
devices would: ICU beds send HL7 ADT/ORU over MLLP (like a monitor or eGateway), ward beds get an HL7 ADT
and then nurse entries every 2 h (and labs at most once per 72 h) through the nurse-entry API.
It runs in its own thread inside the gateway process; the API only queues commands for it.

Data: PhysioNet/CinC 2019 set B (held-out hospital, never used for training), CC BY 4.0.
"""
import json
import queue
import random
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from . import hl7
from .codes import LABS, VITALS
from .mock_monitor import MLLPClient, f32

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "physionet2019.parquet"
BEDS = {"icu": [f"BED{i:02d}" for i in range(1, 7)], "ward": [f"BED{i:02d}" for i in range(7, 13)]}
COLS = ["patient_id", "hour", "ICULOS", "HospAdmTime", "Age", "Gender", *VITALS, *LABS]


@dataclass
class Stay:
    pid: str
    unit: str
    bed: str
    rec: pd.DataFrame          # record rows indexed by record hour
    k: int = 0                 # next record hour to send
    labs: dict = field(default_factory=dict)


def catalog() -> pd.DataFrame:
    """One row per hospital-B patient: id, age, sex, record length, whether the record meets Sepsis-3."""
    d = pd.read_parquet(DATA, columns=["patient_id", "set", "hour", "Age", "Gender", "SepsisLabel"],
                        filters=[("set", "==", "B")])
    g = d.groupby("patient_id")
    c = pd.DataFrame({"age": g.Age.first().round().astype(int), "sex": g.Gender.first().map({1: "эр", 0: "эм"}),
                      "hours": g.hour.max() + 1, "septic": g.SepsisLabel.max().astype(bool)})
    # true onset (demo only): PhysioNet labels start 6 h before the Sepsis-3 onset
    c["onset"] = d[d.SepsisLabel == 1].groupby("patient_id").hour.min() + 6
    return c.reset_index().rename(columns={"patient_id": "pid"})


class Simulator(threading.Thread):
    def __init__(self, mllp_port=2575, http_port=8000, speed=30.0, autofill=0, history=6):
        super().__init__(daemon=True)
        self.mllp_port, self.api = mllp_port, f"http://127.0.0.1:{http_port}/api/observations"
        self.speed, self.autofill, self.history = speed, autofill, history
        self.cat = catalog()
        self._by_pid = self.cat.set_index("pid")[["septic", "onset"]].to_dict("index")
        self.stays: dict[str, Stay] = {}
        self.used: set[str] = set()            # every pid admitted since the last reset (one stay per patient)
        self.lock = threading.Lock()
        self.q: queue.Queue = queue.Queue()
        self.g = 0                             # simulated hours since start
        # simulated clock starts at the current hour in Mongolia (the cloud host runs in UTC)
        self.base = datetime.now(ZoneInfo("Asia/Ulaanbaatar")).replace(tzinfo=None, minute=0, second=0, microsecond=0)
        self.rnd = random.Random(0)
        self.mllp = None

    # ---- called from the API (event-loop thread) ----
    def status(self):
        with self.lock:
            used = {u: sum(s.unit == u for s in self.stays.values()) for u in BEDS}
        return {"enabled": True, "speed": self.speed, "history_h": self.history,
                "units": {u: {"beds": len(b), "used": used[u]} for u, b in BEDS.items()}}

    def query(self, q="", sex="", age_min=None, age_max=None, h_min=None, h_max=None, septic="",
              sort="pid", desc=False, page=0, size=50):
        c = self.cat
        if q:
            c = c[c.pid.str.contains(q.strip(), case=False, regex=False)]
        if sex in ("эр", "эм"):
            c = c[c.sex == sex]
        if age_min is not None:
            c = c[c.age >= age_min]
        if age_max is not None:
            c = c[c.age <= age_max]
        if h_min is not None:
            c = c[c.hours >= h_min]
        if h_max is not None:
            c = c[c.hours <= h_max]
        if septic in ("1", "0"):
            c = c[c.septic == (septic == "1")]
        if sort in c.columns:
            c = c.sort_values(sort, ascending=not desc, kind="stable")
        with self.lock:
            active, used = {p: s.unit for p, s in self.stays.items()}, set(self.used)
        rows = c.iloc[page * size:(page + 1) * size].drop(columns="onset").to_dict("records")
        for r in rows:
            r["state"] = active.get(r["pid"]) or ("done" if r["pid"] in used else "")
        return {"total": int(len(c)), "page": page, "size": size, "rows": rows}

    def truth(self, pid):
        """Ground truth for the demo's 'real sepsis' marker: onset in the patient's hour index
        (record hour = gateway hour, both count from admission). Never shown to the model."""
        r = self._by_pid.get(pid)
        if r is None:
            return None
        return {"septic": bool(r["septic"]), "onset_hour": None if pd.isna(r["onset"]) else int(r["onset"])}

    def admit(self, pid, unit):
        """Reserve a bed now (so the API can answer), the thread sends the HL7 at once."""
        if unit not in BEDS:
            raise ValueError("unit must be icu or ward")
        if pid not in set(self.cat.pid):
            raise ValueError("unknown patient")
        with self.lock:
            if pid in self.used:
                raise ValueError("энэ өвчтөн аль хэдийн хэвтсэн")
            taken = {s.bed for s in self.stays.values()}
            free = [b for b in BEDS[unit] if b not in taken]
            if not free:
                raise ValueError("сул ор алга")
            self.used.add(pid)
            self.stays[pid] = Stay(pid, unit, free[0], rec=None)
        self.q.put(("admit", pid))
        return free[0]

    def discharge(self, pid):
        with self.lock:
            if pid not in self.stays:
                raise ValueError("энэ өвчтөн хэвтээгүй")
        self.q.put(("discharge", pid))

    def reset(self):
        self.q.put(("reset", None))

    def reset_now(self):
        """Forget every stay at once (called by the gateway's periodic demo reset, after it wiped the data)."""
        with self.lock:
            self.stays.clear()
            self.used.clear()

    # ---- simulator thread ----
    def clock(self, h=0.0):
        return self.base + timedelta(hours=self.g + h)

    def _load(self, pid):
        return (pd.read_parquet(DATA, columns=COLS, filters=[("patient_id", "==", pid)])
                .sort_values("hour").set_index("hour"))

    def _post(self, payload):
        req = urllib.request.Request(self.api, json.dumps(payload, default=str).encode(), {"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=30).read()

    def _send_hour(self, s: Stay, when: datetime):
        r = s.rec.loc[s.k]
        unit = "ICU" if s.unit == "icu" else "WARD"
        if s.k == 0:                                                   # admission
            unit_admit = when - timedelta(hours=float(r.ICULOS))
            hosp = None if pd.isna(r.HospAdmTime) else unit_admit + timedelta(seconds=round(float(r.HospAdmTime) * 3600))
            self.mllp.send(hl7.build_adt(self.mllp.ctrl(), s.pid, s.bed, "M" if r.Gender == 1 else "F", unit_admit, hosp,
                                         f32(r.Age), when, unit=unit))
        vit = {c: f32(r[c]) for c in VITALS if not pd.isna(r[c])}
        lab = {c: f32(r[c]) for c in LABS if not pd.isna(r[c])}
        if s.unit == "icu":
            self.mllp.send(hl7.build_oru(self.mllp.ctrl(), s.pid, s.bed, when, {**vit, **lab}, unit=unit))
        else:   # ward: vitals every 2 h (sometimes skipped), labs: first result of each 72 h block
            block = s.k // 72
            lab = {c: v for c, v in lab.items() if s.labs.get(c) != block}
            s.labs.update({c: block for c in lab})
            if s.k % 2 or self.rnd.random() < 0.1:
                vit = {}
            if vit:
                self._post({"pid": s.pid, "when": when + timedelta(minutes=5), "bed": s.bed, "values": vit, "source": "nurse"})
            if lab:
                self._post({"pid": s.pid, "when": when + timedelta(minutes=10), "values": lab, "source": "lab"})
        s.k += 1

    def _discharge(self, pid, when):
        with self.lock:
            s = self.stays.pop(pid, None)
        if s:
            self.mllp.send(hl7.build_discharge(self.mllp.ctrl(), pid, s.bed, when, unit="ICU" if s.unit == "icu" else "WARD"))

    def _do(self, cmd, pid):
        if cmd == "reset":
            with self.lock:
                self.stays.clear()
                self.used.clear()
        elif cmd == "discharge":
            self._discharge(pid, self.clock(-0.5))
        elif cmd == "admit":
            s = self.stays.get(pid)
            if s is None:
                return
            s.rec = self._load(pid)
            # arrives with up to `history` hours already recorded, so the charts are not empty
            back = min(self.history, int(s.rec.index.max()))
            for i in range(back, 0, -1):
                self._send_hour(s, self.clock(-i))

    def _fill(self):
        for unit in BEDS:
            with self.lock:
                n = sum(s.unit == unit for s in self.stays.values())
                used = set(self.used)
            pool = self.cat[(self.cat.hours >= 24) & (self.cat.hours <= 120) & ~self.cat.pid.isin(used)].pid.tolist()
            for _ in range(max(0, self.autofill - n)):
                try:
                    self.admit(self.rnd.choice(pool), unit)
                except ValueError:
                    break

    def run(self):
        while self.mllp is None:
            try:
                self.mllp = MLLPClient("127.0.0.1", self.mllp_port)
            except OSError:
                time.sleep(1)
        next_tick = time.time()
        while True:
            try:   # commands are handled at once; the hour tick happens every `speed` seconds
                cmd, pid = self.q.get(timeout=max(0.0, next_tick - time.time()))
                try:
                    self._do(cmd, pid)
                except Exception as e:  # noqa: BLE001  keep the simulator alive
                    print("sim:", cmd, pid, e)
                continue
            except queue.Empty:
                pass
            if self.autofill:
                self._fill()
            with self.lock:
                live = [s for s in self.stays.values() if s.rec is not None]
            for s in live:
                if s.pid not in self.stays:      # removed by a reset while this tick was running
                    continue
                try:
                    if s.k > s.rec.index.max():
                        self._discharge(s.pid, self.clock(-0.5))   # record ended
                    else:
                        self._send_hour(s, self.clock())
                except Exception as e:  # noqa: BLE001
                    print("sim:", s.pid, e)
            self.g += 1
            next_tick += self.speed
