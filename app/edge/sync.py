"""Store-and-forward sync from the edge gateway to Supabase (PostgREST over HTTPS).

Every change is first written to a local `outbox` table in the same SQLite transaction scope, then a
background task pushes it in order (bulk upserts per table). If the internet or Supabase is down the
rows simply wait in the outbox, so nothing is lost and the ward keeps working offline.
Enabled when SUPABASE_URL and SUPABASE_SERVICE_KEY are set (app/.env). The service key stays on the
gateway; browsers only get the read-only anon key.
"""
import asyncio
import json
import os
import urllib.error
import urllib.request

CONFLICT = {"patients": "pid", "vitals_hourly": "pid,hour", "scores": "pid,hour", "alerts": "id",
            "explanations": "pid,hour,kb_version", "meta": "key"}
ORDER = ["explanations", "alerts", "scores", "vitals_hourly", "meta", "patients"]   # delete order (FKs)


class Sync:
    def __init__(self, db):
        self.url = os.environ["SUPABASE_URL"].rstrip("/")
        self.key = os.environ["SUPABASE_SERVICE_KEY"]
        self.db = db
        self.db.execute("CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY AUTOINCREMENT, tbl TEXT, op TEXT, payload TEXT)")
        self.db.commit()
        self.status = {"pending": 0, "last_error": None, "pushed": 0}

    @staticmethod
    def enabled() -> bool:
        return bool(os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_SERVICE_KEY"))

    def upsert(self, tbl: str, row: dict):
        self.db.execute("INSERT INTO outbox(tbl, op, payload) VALUES(?,?,?)", (tbl, "upsert", json.dumps(row, ensure_ascii=False)))

    def wipe(self):
        self.db.execute("DELETE FROM outbox")
        for t in ORDER:
            self.db.execute("INSERT INTO outbox(tbl, op, payload) VALUES(?,?,?)", (t, "delete", "{}"))

    def _headers(self):
        h = {"apikey": self.key, "Content-Type": "application/json", "Prefer": "resolution=merge-duplicates,return=minimal"}
        if not self.key.startswith("sb_"):          # legacy JWT keys also go in Authorization; new sb_ keys must not
            h["Authorization"] = f"Bearer {self.key}"
        return h

    def _http(self, method: str, path: str, body=None):
        req = urllib.request.Request(f"{self.url}/rest/v1/{path}", None if body is None else json.dumps(body).encode(),
                                     method=method, headers=self._headers())
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()

    def _push(self, batch):
        tbl, op = batch[0]["tbl"], batch[0]["op"]
        if op == "delete":
            key = CONFLICT[tbl].split(",")[0]
            self._http("DELETE", f"{tbl}?{key}=not.is.null")
        else:
            rows = list({json.dumps({k: r[k] for k in CONFLICT[tbl].split(",")}): r
                         for r in (json.loads(b["payload"]) for b in batch)}.values())   # last write wins
            self._http("POST", f"{tbl}?on_conflict={CONFLICT[tbl]}", rows)

    async def run(self, every: float = 2.0):
        """Push the outbox in windows of up to 2000 rows: one bulk upsert per table (parents first),
        so an hour of 8 patients is ~5 requests instead of ~40. A reset (delete) splits the window."""
        upsert_order = ["patients", "vitals_hourly", "scores", "alerts", "explanations", "meta"]
        while True:
            rows = [dict(r) for r in self.db.execute("SELECT * FROM outbox ORDER BY id LIMIT 2000").fetchall()]
            ok = True
            if rows:
                cut = next((k for k, r in enumerate(rows) if r["op"] == "delete"), len(rows))
                seg = rows[:1] if cut == 0 else rows[:cut]
                groups = [seg] if cut == 0 else [[r for r in seg if r["tbl"] == t] for t in upsert_order]
                try:
                    for g in groups:
                        if g:
                            await asyncio.to_thread(self._push, g)
                    self.db.executemany("DELETE FROM outbox WHERE id=?", [(r["id"],) for r in seg])
                    self.db.commit()
                    self.status["pushed"] += len(seg)
                    self.status["last_error"] = None
                except (urllib.error.URLError, TimeoutError, OSError) as e:
                    detail = e.read().decode()[:300] if isinstance(e, urllib.error.HTTPError) else ""
                    self.status["last_error"] = f"{e} {detail}".strip()
                    print("Supabase sync error:", self.status["last_error"])
                    ok = False
            more = self.db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]
            self.status["pending"] = more
            await asyncio.sleep(every * 5 if not ok else (0.05 if more else every))
