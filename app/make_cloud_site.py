"""Build the static, read-only cloud dashboard (deploy/sepsight/) for GitHub Pages / Vercel / Netlify / Cloudflare Pages.

It is the same nurse dashboard (app/webui, React build) in "cloud" mode plus cloud-config.js with the PUBLIC
anon key (read-only by RLS). The service key is never written here. Asset paths are relative, so the site
also works under a sub-path such as https://<user>.github.io/sepsight/.
Usage: .venv/bin/python -m app.make_cloud_site [--no-build]
  (reads SUPABASE_URL / SUPABASE_ANON_KEY from app/.env; builds app/webui with npm unless --no-build)
"""
import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

from .rag import explain  # noqa: F401  (loads app/.env)

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "app" / "webui"
LOCAL = '<meta name="sepsight-mode" content="local">'

ap = argparse.ArgumentParser()
ap.add_argument("--no-build", action="store_true", help="use the existing app/webui/dist")
a = ap.parse_args()
if not a.no_build:
    if not (UI / "node_modules").exists():
        subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=UI, check=True)
    subprocess.run(["npm", "run", "build"], cwd=UI, check=True)
dist = UI / "dist"
html = (dist / "index.html").read_text(encoding="utf-8")
assert LOCAL in html, "dist/index.html has no sepsight-mode meta tag"

out = ROOT / "deploy" / "sepsight"
if out.exists():
    shutil.rmtree(out)
shutil.copytree(dist, out)
(out / "index.html").write_text(html.replace(LOCAL, '<meta name="sepsight-mode" content="cloud">'), encoding="utf-8")
(out / ".nojekyll").write_text("")   # GitHub Pages: serve the files as they are
cfg = {"url": os.environ["SUPABASE_URL"], "anonKey": os.environ["SUPABASE_ANON_KEY"]}
(out / "cloud-config.js").write_text(f"window.SEPSIGHT_CLOUD={json.dumps(cfg)};\n", encoding="utf-8")
print(f"wrote {out}/ (dashboard build in cloud mode + cloud-config.js, anon key only)")
