"""SepSight edge gateway: HL7 MLLP listener + local store + scoring + alerts + HTTP API.

Run:  .venv/bin/python -m app.edge.server  [--mllp-port 2575] [--http-port 8000] [--db app/edge/edge.db]
Monitors (or the mock monitor) send HL7 v2 ADT^A01 / ORU^R01 over MLLP; nurses POST vitals to
/api/observations; the dashboard reads /api/* and listens to /api/events (server-sent events).
All raw data stays in the local SQLite file.
"""
import argparse
import os
import asyncio
import json
import math
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import hl7
from ..codes import LABS, VITALS
from . import engine
from ..rag import explain as rag
from ..rag import isbar as isbar_mod
from ..rag.retriever import KB
from .notify import Telegram, alert_text
from .sync import Sync

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients(pid TEXT PRIMARY KEY, bed TEXT, gender REAL, age REAL,
  unit_admit TEXT, hosp_admit TEXT, first_ts TEXT, mode TEXT, next_due TEXT);
CREATE TABLE IF NOT EXISTS obs(pid TEXT, ts TEXT, hour INTEGER, name TEXT, value REAL, source TEXT);
CREATE INDEX IF NOT EXISTS obs_pid ON obs(pid, hour);
CREATE TABLE IF NOT EXISTS scores(pid TEXT, hour INTEGER, ts TEXT, risk REAL, news2 INTEGER, level TEXT,
  news_missing TEXT, drivers TEXT, model TEXT, PRIMARY KEY(pid, hour));
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY AUTOINCREMENT, pid TEXT, hour INTEGER, ts TEXT,
  kind TEXT, level TEXT, message TEXT, status TEXT DEFAULT 'open', ack_ts TEXT);
CREATE TABLE IF NOT EXISTS hl7_log(ts TEXT, ctrl TEXT, type TEXT, raw TEXT);
CREATE TABLE IF NOT EXISTS explanations(pid TEXT, hour INTEGER, kb_version TEXT, created TEXT, payload TEXT,
  PRIMARY KEY(pid, hour, kb_version));
CREATE TABLE IF NOT EXISTS isbar(pid TEXT, end_ts TEXT, hour INTEGER, created TEXT, payload TEXT, PRIMARY KEY(pid, end_ts));
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY AUTOINCREMENT, pid TEXT, ts TEXT, hour INTEGER, text TEXT, source TEXT);
"""
SHIFT_ENDS = (8, 20)     # handover times (hospital day / night shift)
LEVEL_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}
NEWS_KEEP_H = 6          # a vital older than this is not used for NEWS2
NEWS_REALERT_H = 4       # no repeat NEWS2 alert of the same level within 4 h


class Gateway:
    def __init__(self, db_path: str):
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        if "discharged" not in [r[1] for r in self.db.execute("PRAGMA table_info(patients)")]:
            self.db.execute("ALTER TABLE patients ADD COLUMN discharged TEXT")
        if "forecast" not in [r[1] for r in self.db.execute("PRAGMA table_info(scores)")]:
            self.db.execute("ALTER TABLE scores ADD COLUMN forecast TEXT")
        self.model = engine.Model()
        self.forecaster = engine.Forecaster() if engine.Forecaster.available() else None
        self.kb = KB()
        last = self.db.execute("SELECT MAX(ts) FROM obs").fetchone()[0]   # resume the clock after a restart
        self.clock = _dt(last)
        self.subs: list[asyncio.Queue] = []
        self.sync = Sync(self.db) if Sync.enabled() else None
        self.explain_q: asyncio.Queue | None = None     # ML alerts waiting for an automatic GenAI explanation
        self.isbar_q: asyncio.Queue | None = None       # (pid, shift end) waiting for a handover report
        # ISBAR_AUTO=0: reports only on request (the public demo saves the free LLM quota)
        self.isbar_auto = os.environ.get("ISBAR_AUTO", "1") == "1"
        # RAG_AUTO_MODE: "all" explains every ML alert; "viewed" only when someone opens that patient
        self.explain_mode = os.environ.get("RAG_AUTO_MODE", "all")
        self.explain_pending: set = set()
        self.notify = Telegram() if Telegram.enabled() else None

    def save_explanation(self, pid, hour, out):
        self.db.execute("INSERT OR REPLACE INTO explanations VALUES(?,?,?,?,?)",
                        (pid, hour, self.kb.version, _iso(datetime.now()), json.dumps(out, ensure_ascii=False)))
        if self.sync:
            self.sync.upsert("explanations", {"pid": pid, "hour": hour, "kb_version": self.kb.version,
                                              "created": _iso(datetime.now()), "payload": out})
        self.db.commit()
        self.emit("explanation", {"pid": pid, "hour": hour})

    async def explain_worker(self, gap: float = 4.0):
        """Explain every ML alert once, in the background, so nurses (and the read-only cloud view) see it
        without clicking. Spaced out to stay inside the free LLM quota; cached per patient-hour."""
        while True:
            pid, hour = await self.explain_q.get()
            self.explain_pending.discard((pid, hour))
            if self.db.execute("SELECT 1 FROM explanations WHERE pid=? AND hour=? AND kb_version=?",
                               (pid, hour, self.kb.version)).fetchone():
                continue
            try:
                ctx = rag.prepare(self, pid, hour)
                out = await asyncio.to_thread(rag.generate, ctx, self.kb)
                out["hour"] = hour
                self.save_explanation(pid, hour, out)
            except Exception as e:
                print("auto-explain error:", repr(e)[:200])
            await asyncio.sleep(gap)

    async def make_isbar(self, pid, end):
        ctx = isbar_mod.prepare(self, pid, end)                       # SQLite on the loop thread
        out = await asyncio.to_thread(isbar_mod.generate, ctx, self.kb)
        self.db.execute("INSERT OR REPLACE INTO isbar VALUES(?,?,?,?,?)",
                        (pid, _iso(end), out["hour"], _iso(datetime.now()), json.dumps(out, ensure_ascii=False)))
        self.db.commit()
        self.emit("isbar", {"pid": pid})
        return out

    async def isbar_worker(self, gap: float = 4.0):
        """Handover reports for every patient at each shift end, spaced out for the free LLM quota."""
        while True:
            pid, end = await self.isbar_q.get()
            try:
                await self.make_isbar(pid, end)
            except Exception as e:
                print("isbar error:", pid, repr(e)[:200])
            await asyncio.sleep(gap)

    # ---------- cloud sync (pseudonymised, hourly) ----------
    def push_patient(self, pid):
        if self.sync:
            p = self.db.execute("SELECT pid, bed, gender, age, mode, first_ts, next_due, discharged FROM patients WHERE pid=?", (pid,)).fetchone()
            if p:
                self.sync.upsert("patients", dict(p))

    def push_score(self, pid, hour):
        if not self.sync:
            return
        s = self.db.execute("SELECT * FROM scores WHERE pid=? AND hour=?", (pid, hour)).fetchone()
        self.sync.upsert("scores", {"pid": pid, "hour": hour, "ts": s["ts"], "risk": s["risk"], "news2": s["news2"],
                                    "level": s["level"], "news": json.loads(s["news_missing"]),
                                    "drivers": json.loads(s["drivers"]), "model": s["model"]})
        vals = {r["name"]: r["v"] for r in self.db.execute(
            "SELECT name, AVG(value) v FROM obs WHERE pid=? AND hour=? GROUP BY name", (pid, hour)).fetchall()}
        self.sync.upsert("vitals_hourly", {"pid": pid, "hour": hour, "ts": s["ts"], "vals": vals})

    def push_alert(self, aid):
        if self.sync:
            self.sync.upsert("alerts", dict(self.db.execute("SELECT * FROM alerts WHERE id=?", (aid,)).fetchone()))

    # ---------- events ----------
    def emit(self, kind: str, data: dict):
        for q in self.subs:
            q.put_nowait({"kind": kind, **data})

    # ---------- ingestion ----------
    def admit(self, pid, bed=None, sex=None, unit_admit=None, hosp_admit=None, age=None, mode=None, registered=None):
        # registered = time the patient was registered in the system: hour 0 of the record
        cur = self.db.execute("SELECT * FROM patients WHERE pid=?", (pid,)).fetchone()
        g = {"M": 1.0, "F": 0.0}.get(sex) if sex else None
        if cur is None:
            first = registered.replace(minute=0, second=0, microsecond=0) if registered else None
            self.db.execute("INSERT INTO patients(pid, bed, gender, age, unit_admit, hosp_admit, mode, first_ts) VALUES(?,?,?,?,?,?,?,?)",
                            (pid, bed, g, age, _iso(unit_admit), _iso(hosp_admit), mode, _iso(first)))
        else:
            self.db.execute("""UPDATE patients SET bed=COALESCE(?,bed), gender=COALESCE(?,gender), age=COALESCE(?,age),
              unit_admit=COALESCE(?,unit_admit), hosp_admit=COALESCE(?,hosp_admit), mode=COALESCE(mode,?) WHERE pid=?""",
                            (bed, g, age, _iso(unit_admit), _iso(hosp_admit), mode, pid))
        self.push_patient(pid)
        self.db.commit()
        self.emit("patient", {"pid": pid})

    def discharge(self, pid: str, when: datetime | None):
        self.db.execute("UPDATE patients SET discharged=?, next_due=NULL WHERE pid=?", (_iso(when or self.clock), pid))
        self.db.execute("UPDATE alerts SET status='ack', ack_ts=? WHERE pid=? AND kind='overdue' AND status='open'",
                        (_iso(when or self.clock), pid))
        self.push_patient(pid)
        for r in self.db.execute("SELECT id FROM alerts WHERE pid=? AND kind='overdue'", (pid,)).fetchall():
            self.push_alert(r["id"])
        self.db.commit()
        self.emit("patient", {"pid": pid})

    def observe(self, pid: str, when: datetime, values: dict, source: str, bed=None):
        if self.db.execute("SELECT 1 FROM patients WHERE pid=?", (pid,)).fetchone() is None:
            self.admit(pid, bed=bed, unit_admit=when, mode="ward" if source == "nurse" else "icu")
        p = self.db.execute("SELECT * FROM patients WHERE pid=?", (pid,)).fetchone()
        if p["mode"] is None:
            self.db.execute("UPDATE patients SET mode=? WHERE pid=?", ("ward" if source == "nurse" else "icu", pid))
        if "Age" in values:
            self.db.execute("UPDATE patients SET age=? WHERE pid=?", (values.pop("Age"), pid))
        first = _dt(p["first_ts"])
        if first is None:
            first = when.replace(minute=0, second=0, microsecond=0)
            self.db.execute("UPDATE patients SET first_ts=? WHERE pid=?", (_iso(first), pid))
        hour = engine.hour_of(when, first)
        self.db.executemany("INSERT INTO obs VALUES(?,?,?,?,?,?)",
                            [(pid, _iso(when), hour, k, float(v), source) for k, v in values.items() if v is not None])
        self.db.commit()
        self.score(pid, hour, when)
        self.tick(when)

    # ---------- scoring ----------
    def score(self, pid: str, hour: int, when: datetime):
        p = self.db.execute("SELECT * FROM patients WHERE pid=?", (pid,)).fetchone()
        first, unit = _dt(p["first_ts"]), _dt(p["unit_admit"]) or _dt(p["first_ts"])
        hosp = _dt(p["hosp_admit"])
        info = {"age": p["age"] if p["age"] is not None else np.nan,
                "gender": p["gender"] if p["gender"] is not None else np.nan,
                "iculos0": round((first - unit).total_seconds() / 3600),
                "hosp_adm_time": (hosp - unit).total_seconds() / 3600 if hosp else np.nan}
        obs = pd.read_sql_query("SELECT hour, name, value FROM obs WHERE pid=? AND hour<=? AND name IN (%s)"
                                % ",".join("?" * len(VITALS + LABS)), self.db, params=(pid, hour, *VITALS, *LABS))
        table = engine.hourly_table(pid, obs, info, hour)
        f = engine.featurize(table, self.model.names)
        x = f[self.model.names].iloc[[-1]].to_numpy(np.float32)
        risk, contrib = self.model.score(x)
        risk = float(risk[0])
        drv = engine.drivers(contrib[0], x[0], self.model.names)
        latest = self.latest(pid, when)
        nw = engine.news2(latest["values"], latest.get("o2"), latest.get("avpu"))
        prev = self.db.execute("SELECT level FROM scores WHERE pid=? AND hour<? ORDER BY hour DESC LIMIT 1", (pid, hour)).fetchone()
        fc = None
        if self.forecaster:          # chart only: risk 1..6 h ahead with an 80 % band
            past = {r["hour"]: r["risk"] for r in self.db.execute(
                "SELECT hour, risk FROM scores WHERE pid=? AND hour>=? AND hour<?", (pid, hour - 6, hour)).fetchall()}
            past[hour] = risk
            fc = self.forecaster.predict(dict(zip(self.model.names, x[0].tolist())), past, hour)
        self.db.execute("INSERT OR REPLACE INTO scores(pid, hour, ts, risk, news2, level, news_missing, drivers, model, forecast) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (pid, hour, _iso(when), risk, nw["total"], nw["level"], json.dumps({"parts": nw["parts"], "missing": nw["missing"]}),
                         engine.dumps(drv), self.model.version, json.dumps(fc) if fc else None))
        # ---- alerts ----  (all endpoints are async: one thread owns the SQLite connection)
        if risk >= engine.THRESHOLD:
            recent = self.db.execute("SELECT 1 FROM alerts WHERE pid=? AND kind='ml' AND hour>?",
                                     (pid, hour - engine.REFRACTORY_H)).fetchone()
            if not recent:
                self.alert(pid, hour, when, "ml", "high", f"Сепсисийн эрсдэл {risk:.0%} (босго {engine.THRESHOLD:.0%})")
        same = self.db.execute("SELECT 1 FROM alerts WHERE pid=? AND kind='news2' AND level=? AND hour>?",
                               (pid, nw["level"], hour - NEWS_REALERT_H)).fetchone()
        if LEVEL_RANK[nw["level"]] >= 2 and not same and (prev is None or LEVEL_RANK[prev["level"]] < LEVEL_RANK[nw["level"]]):
            self.alert(pid, hour, when, "news2", nw["level"], f"NEWS2 = {nw['total']} ({_lvl(nw['level'])})")
        if p["mode"] == "ward" and latest["vitals_ts"]:
            due = latest["vitals_ts"] + timedelta(hours=engine.recheck_hours(nw["level"]))
            self.db.execute("UPDATE patients SET next_due=? WHERE pid=?", (_iso(due), pid))
        self.push_patient(pid)
        self.push_score(pid, hour)
        self.db.commit()
        self.emit("score", {"pid": pid, "hour": hour, "risk": risk, "news2": nw["total"]})

    def latest(self, pid: str, when: datetime) -> dict:
        rows = self.db.execute("""SELECT name, value, ts FROM obs WHERE pid=? AND ts<=? AND ts>=? ORDER BY ts""",
                               (pid, _iso(when), _iso(when - timedelta(hours=NEWS_KEEP_H)))).fetchall()
        vals, vts, o2, avpu = {}, None, None, None
        for r in rows:
            if r["name"] in VITALS:
                vals[r["name"]] = r["value"]
                vts = _dt(r["ts"])
            elif r["name"] == "SuppO2":
                o2 = bool(r["value"])
            elif r["name"] == "AVPU":
                avpu = "A" if r["value"] == 0 else "V"
        return {"values": vals, "vitals_ts": vts, "o2": o2, "avpu": avpu}

    def alert(self, pid, hour, when, kind, level, msg):
        cur = self.db.execute("INSERT INTO alerts(pid, hour, ts, kind, level, message) VALUES(?,?,?,?,?,?)",
                              (pid, hour, _iso(when), kind, level, msg))
        self.push_alert(cur.lastrowid)
        self.db.commit()
        if kind == "ml" and self.explain_q is not None and self.explain_mode == "all":
            self.explain_q.put_nowait((pid, hour))
        if self.notify and self.notify.wants(kind, level):
            p = self.db.execute("SELECT bed, mode FROM patients WHERE pid=?", (pid,)).fetchone()
            s = self.db.execute("SELECT risk, news2, level FROM scores WHERE pid=? AND hour<=? ORDER BY hour DESC LIMIT 1", (pid, hour)).fetchone()
            self.notify.push(alert_text(p["bed"] if p else "?", p["mode"] if p else None, kind, level, msg,
                                        s["risk"] if s else None, s["news2"] if s else None, s["level"] if s else None,
                                        when, self.notify.link))
        self.emit("alert", {"id": cur.lastrowid, "pid": pid, "alert_kind": kind, "message": msg})

    def tick(self, when: datetime):
        """Advance the gateway clock (simulated time in the demo) and raise overdue-observation alerts."""
        if self.clock and when <= self.clock:
            return
        prev, self.clock = self.clock, when
        if prev and self.isbar_q is not None and self.isbar_auto:   # a shift ended since the last tick
            for h in SHIFT_ENDS:
                b = when.replace(hour=h, minute=0, second=0, microsecond=0)
                for end in (b - timedelta(days=1), b):
                    if prev < end <= when:
                        for r in self.db.execute("SELECT pid FROM patients WHERE discharged IS NULL").fetchall():
                            self.isbar_q.put_nowait((r["pid"], end))
        for p in self.db.execute("SELECT pid, next_due, first_ts FROM patients WHERE mode='ward' AND next_due IS NOT NULL AND discharged IS NULL").fetchall():
            due = _dt(p["next_due"])
            if when > due + timedelta(minutes=15):
                done = self.db.execute("SELECT 1 FROM alerts WHERE pid=? AND kind='overdue' AND message LIKE ?",
                                       (p["pid"], f"%{due:%H:%M}%")).fetchone()
                if not done:
                    hour = engine.hour_of(when, _dt(p["first_ts"]))
                    self.alert(p["pid"], hour, when, "overdue", "info", f"Хэмжилт хоцорсон: {due:%m/%d %H:%M}-д хийх байсан")
        if self.sync:
            self.sync.upsert("meta", {"key": "clock", "value": _iso(when)})
            self.db.commit()
        self.emit("clock", {"clock": _iso(when)})


def _iso(d):
    return d.isoformat(timespec="seconds") if isinstance(d, datetime) else d


def _dt(s):
    return datetime.fromisoformat(s) if s else None


def _lvl(level):
    return {"none": "эрсдэлгүй", "low": "бага", "medium": "дунд", "high": "өндөр"}[level]


def _clean(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else v


# ---------------- MLLP server ----------------
async def mllp_handler(gw: Gateway, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    buf = b""
    while data := await reader.read(65536):
        buf += data
        while hl7.EB + hl7.CR in buf:
            raw, buf = buf.split(hl7.EB + hl7.CR, 1)
            msg = raw.split(hl7.SB, 1)[-1].decode("utf-8", "replace")
            code = "AA"
            try:
                m = hl7.parse(msg)
                gw.db.execute("INSERT INTO hl7_log VALUES(?,?,?,?)", (_iso(datetime.now()), m.get("ctrl"), m.get("type"), msg))
                if m["type"] == "ADT^A03":
                    gw.discharge(m["pid"], m.get("when"))
                elif m["type"].startswith("ADT"):
                    gw.admit(m["pid"], m.get("bed"), m.get("sex"), m.get("unit_admit"), m.get("hosp_admit"),
                             m["values"].get("Age"), mode="icu" if m.get("unit", "ICU") == "ICU" else "ward", registered=m.get("when"))
                elif m["type"].startswith("ORU"):
                    gw.observe(m["pid"], m["when"], m["values"], "monitor", bed=m.get("bed"))
            except Exception as e:  # never drop the connection on one bad message: NACK it
                print("HL7 error:", repr(e))
                code, m = "AE", {"ctrl": "?"}
            writer.write(hl7.frame(hl7.ack(m.get("ctrl", "?"), datetime.now(), code)))
            await writer.drain()
    writer.close()


# ---------------- HTTP API ----------------
class NurseEntry(BaseModel):
    pid: str
    when: datetime | None = None
    bed: str | None = None
    values: dict[str, float | None]
    supp_o2: bool | None = None
    avpu: str | None = None      # A, V, P, U (or C for new confusion)
    o2_device: str | None = None  # none, nasal, mask, niv, vent (paper chart "Зохиомол амьсгал · төрөл")
    note: str | None = None      # free text ("Эмчилгээ, сувилгаанд гарсан онцлог байдал"); never sent to an LLM
    source: str = "nurse"


O2_DEVICES = ["none", "nasal", "mask", "niv", "vent"]


def make_app(gw: Gateway, mllp_port: int, sim=None, sim_demo=False):
    def wipe():
        for t in ["patients", "obs", "scores", "alerts", "hl7_log", "explanations", "isbar", "notes"]:
            gw.db.execute(f"DELETE FROM {t}")
        if gw.sync:
            gw.sync.wipe()
            gw.sync.upsert("meta", {"key": "threshold", "value": engine.THRESHOLD})
        gw.db.commit()
        gw.clock = None
        gw.emit("reset", {})

    @asynccontextmanager
    async def lifespan(app):
        server = await asyncio.start_server(lambda r, w: mllp_handler(gw, r, w), os.environ.get("MLLP_HOST", "0.0.0.0"), mllp_port)
        print(f"MLLP listening on :{mllp_port}")
        if os.environ.get("RAG_AUTO", "1") == "1" and (os.environ.get("GEMINI_API_KEY") or os.environ.get("GROQ_API_KEY")):
            gw.explain_q = asyncio.Queue()
            gw.explain_task = asyncio.create_task(gw.explain_worker())
            print("auto GenAI explanations: on")
        if gw.notify:
            gw.notify_task = asyncio.create_task(gw.notify.run())
            print("telegram notifications: on", sorted(gw.notify.kinds))
        gw.isbar_q = asyncio.Queue()                 # handover reports work with or without an LLM (template)
        gw.isbar_task = asyncio.create_task(gw.isbar_worker())
        if gw.sync:
            gw.sync.upsert("meta", {"key": "threshold", "value": engine.THRESHOLD})
            gw.db.commit()
            gw.sync_task = asyncio.create_task(gw.sync.run())  # keep a reference
            print("Supabase sync on:", gw.sync.url)
        def demo_admits():
            if sim_demo:                 # the 8 demo patients first (before autofill can take their beds)
                ids = [p["source_id"] for p in json.load(open(Path(__file__).resolve().parents[2] / "demo" / "demo_data.json"))["patients"]]
                for i, pid in enumerate(ids[:8]):
                    try:
                        sim.admit(pid, "icu" if i < 4 else "ward")
                    except ValueError as e:      # never block the gateway start
                        print("sim demo admit:", pid, e)

        async def periodic_reset(every_h: int):
            """Kept awake 24/7 (uptime pings), the demo would fill the free database: start over every N simulated hours."""
            last = sim.g
            while True:
                await asyncio.sleep(30)
                if sim.g - last >= every_h:
                    last = sim.g
                    sim.reset_now()
                    wipe()
                    demo_admits()
                    print(f"demo reset after {every_h} simulated hours")

        if sim:
            wipe()                       # the simulator owns the data: start clean
            demo_admits()
            sim.start()
            reset_h = int(os.environ.get("SIM_RESET_H", "0"))
            if reset_h:
                gw.reset_task = asyncio.create_task(periodic_reset(reset_h))
            print(f"simulator on: {sim.speed:g} s per simulated hour, autofill {sim.autofill}")
        yield
        server.close()

    app = FastAPI(title="SepSight edge gateway", lifespan=lifespan)

    @app.get("/api/patients")
    async def patients(include_discharged: bool = False):
        out = []
        where = "" if include_discharged else "WHERE discharged IS NULL"
        for p in gw.db.execute(f"SELECT * FROM patients {where} ORDER BY bed").fetchall():
            s = gw.db.execute("SELECT * FROM scores WHERE pid=? ORDER BY hour DESC LIMIT 1", (p["pid"],)).fetchone()
            n_open = gw.db.execute("SELECT COUNT(*) FROM alerts WHERE pid=? AND status='open'", (p["pid"],)).fetchone()[0]
            hist = [r[0] for r in gw.db.execute("SELECT risk FROM (SELECT hour, risk FROM scores WHERE pid=? ORDER BY hour DESC LIMIT 24) ORDER BY hour", (p["pid"],))]
            out.append({"pid": p["pid"], "bed": p["bed"], "age": _clean(p["age"]), "gender": p["gender"], "mode": p["mode"],
                        "next_due": p["next_due"], "open_alerts": n_open, "risk_hist": hist,
                        "latest": gw.latest(p["pid"], gw.clock)["values"] if gw.clock else {},
                        "score": None if s is None else {"hour": s["hour"], "ts": s["ts"], "risk": s["risk"], "news2": s["news2"],
                                                         "level": s["level"], "news": json.loads(s["news_missing"]),
                                                         "drivers": json.loads(s["drivers"])}})
        return {"clock": _iso(gw.clock), "threshold": engine.THRESHOLD, "isbar_auto": gw.isbar_auto, "patients": out}

    @app.get("/api/patients/{pid}")
    async def patient(pid: str):
        p = gw.db.execute("SELECT * FROM patients WHERE pid=?", (pid,)).fetchone()
        if p is None:
            raise HTTPException(404)
        obs = pd.read_sql_query("SELECT hour, name, value FROM obs WHERE pid=?", gw.db, params=(pid,))
        sc = pd.read_sql_query("SELECT hour, ts, risk, news2, level, news_missing, drivers, forecast FROM scores WHERE pid=? ORDER BY hour", gw.db, params=(pid,))
        wide = obs.pivot_table(index="hour", columns="name", values="value", aggfunc="mean") if len(obs) else pd.DataFrame()
        series = {c: {int(h): float(v) for h, v in wide[c].dropna().items()} for c in wide.columns}
        al = [dict(r) for r in gw.db.execute("SELECT * FROM alerts WHERE pid=? ORDER BY id", (pid,)).fetchall()]
        last_fc = sc.forecast.iloc[-1] if len(sc) and sc.forecast.iloc[-1] else None
        notes = [dict(r) for r in gw.db.execute("SELECT id, ts, hour, text, source FROM notes WHERE pid=? ORDER BY id", (pid,)).fetchall()]
        return {"patient": dict(p), "series": series, "alerts": al, "notes": notes,
                "first_ts": p["first_ts"], "truth": sim.truth(pid) if sim else None,
                "forecast": {"from_hour": int(sc.hour.iloc[-1]), "points": json.loads(last_fc)} if last_fc else None,
                "scores": [{**{k: v for k, v in r.items() if k not in ("news_missing", "forecast")}, "news": json.loads(r["news_missing"]),
                            "drivers": json.loads(r["drivers"]), "forecast": json.loads(r["forecast"]) if r["forecast"] else None}
                           for r in sc.to_dict("records")]}

    @app.get("/api/patients/{pid}/isbar")
    async def get_isbar(pid: str):
        r = gw.db.execute("SELECT payload, end_ts FROM isbar WHERE pid=? ORDER BY end_ts DESC LIMIT 1", (pid,)).fetchone()
        return {**json.loads(r["payload"]), "end_ts": r["end_ts"]} if r else None

    @app.post("/api/patients/{pid}/isbar")
    async def new_isbar(pid: str):
        """Handover report now (shift = last 12 h up to the gateway clock)."""
        if not gw.db.execute("SELECT 1 FROM patients WHERE pid=?", (pid,)).fetchone() or not gw.clock:
            raise HTTPException(404)
        try:
            out = await gw.make_isbar(pid, gw.clock)
        except KeyError as e:
            raise HTTPException(409, str(e))
        return {**out, "end_ts": _iso(gw.clock)}

    @app.get("/api/isbar")
    async def handover():
        """Latest report of every admitted patient (the unit handover sheet)."""
        out = []
        for p in gw.db.execute("SELECT pid, bed, mode FROM patients WHERE discharged IS NULL ORDER BY bed").fetchall():
            r = gw.db.execute("SELECT payload, end_ts FROM isbar WHERE pid=? ORDER BY end_ts DESC LIMIT 1", (p["pid"],)).fetchone()
            out.append({"pid": p["pid"], "bed": p["bed"], "mode": p["mode"],
                        "report": {**json.loads(r["payload"]), "end_ts": r["end_ts"]} if r else None})
        return out

    @app.post("/api/isbar/all")
    async def handover_all():
        """Queue a report for every admitted patient now (spaced out by the worker)."""
        n = 0
        for p in gw.db.execute("SELECT pid FROM patients WHERE discharged IS NULL").fetchall():
            gw.isbar_q.put_nowait((p["pid"], gw.clock))
            n += 1
        return {"queued": n}

    @app.get("/api/patients/{pid}/explain")
    async def explain(pid: str, hour: int | None = None, refresh: bool = False, cached_only: bool = False):
        """GenAI explanation of the score at `hour` (default: latest). Cached per patient-hour and KB version."""
        if hour is None:
            row = gw.db.execute("SELECT MAX(hour) FROM scores WHERE pid=?", (pid,)).fetchone()
            if row[0] is None:
                raise HTTPException(404, "оноо алга")
            hour = row[0]
        if cached_only:   # latest stored explanation (e.g. made automatically for an ML alert), never calls the LLM
            if gw.explain_mode == "viewed" and gw.explain_q is not None:   # a nurse opened this patient: explain its latest ML alert
                a = gw.db.execute("SELECT MAX(hour) FROM alerts WHERE pid=? AND kind='ml'", (pid,)).fetchone()[0]
                if a is not None and (pid, a) not in gw.explain_pending and not gw.db.execute(
                        "SELECT 1 FROM explanations WHERE pid=? AND hour=? AND kb_version=?", (pid, a, gw.kb.version)).fetchone():
                    gw.explain_pending.add((pid, a))
                    gw.explain_q.put_nowait((pid, a))
            c = gw.db.execute("SELECT payload FROM explanations WHERE pid=? AND kb_version=? ORDER BY hour DESC LIMIT 1",
                              (pid, gw.kb.version)).fetchone()
            if not c:
                raise HTTPException(404, "тайлбар алга")
            return {**json.loads(c[0]), "cached": True}
        if not refresh:
            c = gw.db.execute("SELECT payload FROM explanations WHERE pid=? AND hour=? AND kb_version=?",
                              (pid, hour, gw.kb.version)).fetchone()
            if c:
                return {**json.loads(c[0]), "cached": True}
        try:
            ctx = rag.prepare(gw, pid, hour)                       # DB work on the event-loop thread
        except KeyError:
            raise HTTPException(404, "оноо алга")
        out = await asyncio.to_thread(rag.generate, ctx, gw.kb)    # network call off the loop
        out["hour"] = hour
        gw.save_explanation(pid, hour, out)
        return {**out, "cached": False}

    @app.get("/api/sync")
    async def sync_status():
        if not gw.sync:
            return {"enabled": False}
        gw.sync.status["pending"] = gw.db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]
        return {"enabled": True, "url": gw.sync.url, **gw.sync.status}

    @app.get("/cloud-config.js")
    async def cloud_config():
        from fastapi.responses import Response
        cfg = {"url": os.environ.get("SUPABASE_URL", ""), "anonKey": os.environ.get("SUPABASE_ANON_KEY", "")}
        return Response(f"window.SEPSIGHT_CLOUD={json.dumps(cfg)};", media_type="application/javascript")

    @app.get("/api/alerts")
    async def alerts(status: str = "open"):
        return [dict(r) for r in gw.db.execute("SELECT * FROM alerts WHERE status=? AND pid NOT IN (SELECT pid FROM patients WHERE discharged IS NOT NULL) ORDER BY id DESC LIMIT 200", (status,)).fetchall()]

    @app.post("/api/alerts/{aid}/ack")
    async def ack(aid: int):
        gw.db.execute("UPDATE alerts SET status='ack', ack_ts=? WHERE id=?", (_iso(gw.clock or datetime.now()), aid))
        gw.push_alert(aid)
        gw.db.commit()
        gw.emit("ack", {"id": aid})
        return {"ok": True}

    @app.post("/api/observations")
    async def nurse(e: NurseEntry):
        when = e.when or gw.clock or datetime.now()
        vals = {k: v for k, v in e.values.items() if v is not None}
        note = (e.note or "").strip()[:2000]
        if not vals and not note and e.supp_o2 is None and not e.avpu and not e.o2_device:
            raise HTTPException(422, "nothing to save")
        o2 = e.supp_o2
        if e.o2_device in O2_DEVICES:
            vals["O2Dev"] = float(O2_DEVICES.index(e.o2_device))
            o2 = e.o2_device != "none"
        if o2 is None and vals.get("FiO2") is not None and vals["FiO2"] > 0.21:
            o2 = True                    # FiO2 above room air means supplemental oxygen
        if o2 is not None:
            vals["SuppO2"] = 1.0 if o2 else 0.0
        avpu = e.avpu
        if not avpu and vals.get("GCS") is not None:
            avpu = "A" if vals["GCS"] >= 15 else "C"   # GCS below 15 counts as new confusion (NEWS2 CVPU)
        if avpu:
            vals["AVPU"] = 0.0 if avpu.upper() == "A" else 1.0
        if vals:
            gw.observe(e.pid, when, vals, e.source, bed=e.bed)
        if note:
            p = gw.db.execute("SELECT first_ts FROM patients WHERE pid=?", (e.pid,)).fetchone()
            if p is None:
                raise HTTPException(404, "unknown patient")
            first = _dt(p["first_ts"]) or when
            gw.db.execute("INSERT INTO notes(pid, ts, hour, text, source) VALUES(?,?,?,?,?)",
                          (e.pid, _iso(when), engine.hour_of(when, first), note, e.source))
            gw.db.commit()
            gw.emit("note", {"pid": e.pid})
        return {"ok": True}

    @app.post("/api/reset")
    async def reset(request: Request):
        # On the public demo (PUBLIC_DEMO=1) only the container's own start script may wipe the data.
        if os.environ.get("PUBLIC_DEMO") == "1" and request.client.host not in ("127.0.0.1", "::1"):
            raise HTTPException(403, "public demo: reset disabled")
        wipe()
        if sim:
            sim.reset()
        return {"ok": True}

    # ---- patient simulator (demo): pick hospital-B patients and admit them to a bed ----
    def need_sim():
        if not sim:
            raise HTTPException(404, "simulator is off (start the gateway with --sim)")
        return sim

    @app.api_route("/api/sim", methods=["GET", "HEAD"])    # HEAD: uptime monitors (UptimeRobot free plan)
    async def sim_status():
        return sim.status() if sim else {"enabled": False}

    @app.get("/api/sim/catalog")
    async def sim_catalog(q: str = "", sex: str = "", age_min: int | None = None, age_max: int | None = None,
                          h_min: int | None = None, h_max: int | None = None, septic: str = "",
                          sort: str = "pid", desc: bool = False, page: int = 0, size: int = 50):
        return need_sim().query(q, sex, age_min, age_max, h_min, h_max, septic, sort, desc, max(0, page), min(max(size, 1), 200))

    class Admit(BaseModel):
        pid: str
        unit: str

    @app.post("/api/sim/admit")
    async def sim_admit(a: Admit):
        try:
            return {"ok": True, "bed": need_sim().admit(a.pid, a.unit)}
        except ValueError as e:
            raise HTTPException(409, str(e))

    @app.post("/api/sim/discharge/{pid}")
    async def sim_discharge(pid: str):
        try:
            need_sim().discharge(pid)
        except ValueError as e:
            raise HTTPException(409, str(e))
        return {"ok": True}

    @app.get("/api/events")
    async def events():
        q: asyncio.Queue = asyncio.Queue()
        gw.subs.append(q)

        async def stream():
            try:
                while True:
                    ev = await q.get()
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            finally:
                gw.subs.remove(q)
        return StreamingResponse(stream(), media_type="text/event-stream")

    # nurse dashboard: the React build (`npm ci && npm run build` in app/webui)
    web = Path(__file__).resolve().parents[1] / "webui" / "dist"
    if (web / "index.html").exists():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    else:
        print("dashboard build missing: run `npm ci && npm run build` in app/webui (API still works)")
    return app


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mllp-port", type=int, default=2575)
    ap.add_argument("--http-port", type=int, default=8000)
    ap.add_argument("--db", default=str(Path(__file__).with_name("edge.db")))
    ap.add_argument("--sim", action="store_true", help="run the patient simulator (demo) inside the gateway")
    ap.add_argument("--sim-speed", type=float, default=float(os.environ.get("SIM_SPEED", 30)), help="seconds per simulated hour")
    ap.add_argument("--sim-autofill", type=int, default=int(os.environ.get("SIM_AUTOFILL", 0)),
                    help="keep at least N patients per unit (public demo)")
    ap.add_argument("--sim-demo", action="store_true", help="admit the 8 demo patients at start")
    a = ap.parse_args()
    gw = Gateway(a.db)
    sim = None
    if a.sim:
        from ..sim import Simulator
        sim = Simulator(a.mllp_port, a.http_port, a.sim_speed, a.sim_autofill)
    uvicorn.run(make_app(gw, a.mllp_port, sim, a.sim_demo), host="0.0.0.0", port=a.http_port, log_level="warning")


if __name__ == "__main__":
    main()
