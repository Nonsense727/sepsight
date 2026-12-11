"""Latest Render deploy status of the demo service (helper for deploy scripts). Never prints secrets."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import make_space as m  # noqa: E402

m.env()
name = sys.argv[1] if len(sys.argv) > 1 else "sepsight-us"
s = [x["service"] for x in m.render("GET", f"/services?name={name}&limit=5")][0]
d = m.render("GET", f"/services/{s['id']}/deploys?limit=1")[0]["deploy"]
print(d["status"], d.get("createdAt"), d.get("finishedAt"))
