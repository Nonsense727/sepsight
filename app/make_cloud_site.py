"""Build the static, read-only cloud dashboard (deploy/sepsight/) for Vercel / Netlify / Cloudflare Pages.

It is the same app/web/index.html in "cloud" mode plus cloud-config.js with the PUBLIC anon key
(read-only by RLS). The service key is never written here.
Usage: .venv/bin/python -m app.make_cloud_site   (reads SUPABASE_URL / SUPABASE_ANON_KEY from app/.env)
"""
import json
import os
from pathlib import Path

from .rag import explain  # noqa: F401  (loads app/.env)

ROOT = Path(__file__).resolve().parents[1]
out = ROOT / "deploy" / "sepsight"
out.mkdir(parents=True, exist_ok=True)
html = (ROOT / "app" / "web" / "index.html").read_text(encoding="utf-8")
html = html.replace('<meta name="sepsight-mode" content="local">', '<meta name="sepsight-mode" content="cloud">')
(out / "index.html").write_text(html, encoding="utf-8")
cfg = {"url": os.environ["SUPABASE_URL"], "anonKey": os.environ["SUPABASE_ANON_KEY"]}
(out / "cloud-config.js").write_text(f"window.SEPSIGHT_CLOUD={json.dumps(cfg)};\n", encoding="utf-8")
print(f"wrote {out}/index.html and cloud-config.js (anon key only)")
