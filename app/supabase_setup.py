"""One-command Supabase setup with a personal access token (Supabase Management API, free).

Put SUPABASE_ACCESS_TOKEN (https://supabase.com/dashboard/account/tokens) in app/.env, then run
  .venv/bin/python -m app.supabase_setup [project-ref]
It picks the project (the only one, or the given ref / SUPABASE_PROJECT_REF), runs supabase/schema.sql,
fetches the project's anon and service_role keys and writes SUPABASE_URL / SUPABASE_ANON_KEY /
SUPABASE_SERVICE_KEY into app/.env. Secret values are never printed.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

from .rag import explain  # noqa: F401  (loads app/.env into os.environ)

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / "app" / ".env"
API = "https://api.supabase.com/v1"


def call(method, path, body=None):
    req = urllib.request.Request(API + path, None if body is None else json.dumps(body).encode(), method=method,
                                 headers={"Authorization": f"Bearer {os.environ['SUPABASE_ACCESS_TOKEN']}",
                                          "Content-Type": "application/json", "User-Agent": "sepsight-setup"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            txt = r.read().decode()
            return json.loads(txt) if txt else None
    except urllib.error.HTTPError as e:
        sys.exit(f"Supabase API {method} {path} -> HTTP {e.code}: {e.read().decode()[:300]}")


def set_env(updates: dict):
    lines = ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []
    done = set()
    for i, ln in enumerate(lines):
        k = ln.split("=", 1)[0].strip()
        if k in updates:
            lines[i], _ = f"{k}={updates[k]}", done.add(k)
    lines += [f"{k}={v}" for k, v in updates.items() if k not in done]
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ENV.chmod(0o600)


def main():
    if not os.environ.get("SUPABASE_ACCESS_TOKEN"):
        sys.exit("SUPABASE_ACCESS_TOKEN is not set in app/.env")
    projects = call("GET", "/projects")
    print("projects:", [(p["name"], p["id"], p.get("region"), p.get("status")) for p in projects])
    ref = (sys.argv[1] if len(sys.argv) > 1 else None) or os.environ.get("SUPABASE_PROJECT_REF")
    if not ref:
        if len(projects) != 1:
            sys.exit("several projects: pass the project ref as an argument")
        ref = projects[0]["id"]
    call("POST", f"/projects/{ref}/database/query", {"query": (ROOT / "supabase" / "schema.sql").read_text()})
    print("schema applied")
    tables = call("POST", f"/projects/{ref}/database/query",
                  {"query": "select table_name from information_schema.tables where table_schema='public' order by 1"})
    print("public tables/views:", [t["table_name"] for t in tables])
    keys = {k["name"]: k["api_key"] for k in call("GET", f"/projects/{ref}/api-keys") if k.get("api_key")}
    if not {"anon", "service_role"} <= keys.keys():
        sys.exit(f"anon/service_role keys not found (got {sorted(keys)})")
    set_env({"SUPABASE_URL": f"https://{ref}.supabase.co", "SUPABASE_ANON_KEY": keys["anon"],
             "SUPABASE_SERVICE_KEY": keys["service_role"], "SUPABASE_PROJECT_REF": ref})
    print(f"wrote SUPABASE_URL / SUPABASE_ANON_KEY / SUPABASE_SERVICE_KEY for project {ref} to app/.env (values not shown)")


if __name__ == "__main__":
    main()
