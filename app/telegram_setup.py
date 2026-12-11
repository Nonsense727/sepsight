"""Find the Telegram chat for SepSight alerts and send a test message.

1. Create a bot with @BotFather, put TELEGRAM_BOT_TOKEN=... in app/.env
2. Add the bot to your group (or open the bot and press Start), then send any message there
3. .venv/bin/python -m app.telegram_setup
Writes TELEGRAM_CHAT_ID into app/.env (the token is never printed) and sends a test message.
"""
import json
import os
import urllib.request
from pathlib import Path

ENV = Path(__file__).resolve().parent / ".env"


def env():
    for line in ENV.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            if v.strip().strip('"'):
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def call(method, body=None):
    url = f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/{method}"
    req = urllib.request.Request(url, json.dumps(body).encode() if body else None,
                                 {"Content-Type": "application/json", "User-Agent": "SepSight/1.0"})
    return json.load(urllib.request.urlopen(req, timeout=20))


def main():
    env()
    me = call("getMe")["result"]
    print("bot:", "@" + me["username"])
    chats = {}
    for u in call("getUpdates")["result"]:
        m = u.get("message") or u.get("my_chat_member") or u.get("channel_post") or {}
        c = m.get("chat")
        if c:
            chats[c["id"]] = c.get("title") or c.get("username") or c.get("first_name") or ""
    if not chats:
        print("No chat yet: add the bot to a group (or press Start in the bot), send a message there, run again.")
        return
    for cid, name in chats.items():
        print(f"chat {cid}: {name}")
    cid = next((c for c in chats if c < 0), next(iter(chats)))      # prefer a group (negative id)
    lines = [l for l in ENV.read_text().splitlines() if not l.startswith("TELEGRAM_CHAT_ID=")]
    lines.append(f"TELEGRAM_CHAT_ID={cid}")
    ENV.write_text("\n".join(lines) + "\n")
    os.chmod(ENV, 0o600)
    call("sendMessage", {"chat_id": cid, "text": "✅ SepSight: Telegram мэдэгдэл холбогдлоо. Дохио гарахад энд ирнэ (нэргүй: ор, эрсдэл, NEWS2)."})
    print(f"TELEGRAM_CHAT_ID={cid} saved to app/.env, test message sent.")


if __name__ == "__main__":
    main()
