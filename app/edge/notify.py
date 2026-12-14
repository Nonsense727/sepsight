"""Telegram notifications for alerts (optional).

Enabled when TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set. Messages carry no identity: bed, unit,
alert type, risk and NEWS2 only (patient ids in the demo are PhysioNet pseudonyms, but a real ward would
have record numbers, so they are left out). Sent from a background task, at most TELEGRAM_MAX_PER_HOUR
per real hour (default 10), so a busy simulated ward does not flood the chat.

TELEGRAM_KINDS selects what is sent: "ml" (ML sepsis alert), "news2_high" (NEWS2 >= 7 / high),
"news2" (any NEWS2 level rise), "overdue". Default: "ml,news2_high".
"""
import asyncio
import json
import os
import time
import urllib.request


class Telegram:
    def __init__(self):
        self.token = os.environ["TELEGRAM_BOT_TOKEN"]
        self.chat = os.environ["TELEGRAM_CHAT_ID"]
        self.kinds = set(os.environ.get("TELEGRAM_KINDS", "ml,news2_high").split(","))
        self.cap = int(os.environ.get("TELEGRAM_MAX_PER_HOUR", "10"))
        self.link = os.environ.get("PUBLIC_URL", "")
        self.q: asyncio.Queue = asyncio.Queue()
        self.sent: list[float] = []
        self.dropped = 0

    @staticmethod
    def enabled() -> bool:
        return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))

    def wants(self, kind: str, level: str) -> bool:
        return (kind in self.kinds or (kind == "news2" and level == "high" and "news2_high" in self.kinds))

    def push(self, text: str):
        self.q.put_nowait(text)

    def send(self, text: str) -> bool:
        body = {"chat_id": self.chat, "text": text, "disable_web_page_preview": True}
        req = urllib.request.Request(f"https://api.telegram.org/bot{self.token}/sendMessage", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "User-Agent": "SepSight/1.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r).get("ok", False)

    async def run(self):
        while True:
            text = await self.q.get()
            now = time.time()
            self.sent = [t for t in self.sent if now - t < 3600]
            if len(self.sent) >= self.cap:          # hourly cap reached: count it, say so in the next message
                self.dropped += 1
                continue
            if self.dropped:
                text += f"\n(өмнөх цагт {self.dropped} мэдэгдэл хязгаараас болж илгээгдээгүй)"
                self.dropped = 0
            try:
                await asyncio.to_thread(self.send, text)
                self.sent.append(now)
            except Exception as e:  # never let notifications break the gateway
                print("telegram:", repr(e)[:160])
            await asyncio.sleep(1.1)                 # Telegram: about 1 message per second per chat


def alert_text(bed: str, mode: str, kind: str, level: str, msg: str, risk, news2, news_level, when, link: str = "") -> str:
    unit = "тасаг" if mode == "ward" else "ЭМТ"
    head = {"ml": "🔴 Сепсисийн ML дохио", "news2": "🟠 NEWS2 дохио", "overdue": "⏰ Хоцорсон хэмжилт"}.get(kind, kind)
    lvl = {"none": "эрсдэлгүй", "low": "бага", "medium": "дунд", "high": "өндөр"}.get(news_level, news_level)
    lines = [f"{head} · {bed} ({unit}) · {when:%m/%d %H:%M}", msg]
    if risk is not None:
        lines.append(f"Эрсдэл {risk * 100:.1f}% · NEWS2 {news2} ({lvl})")
    lines.append("Шийдвэр дэмжих дохио, онош биш.")
    if link:
        lines.append(link)
    return "\n".join(lines)
