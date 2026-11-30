"""Fill the sandbox's database copy with a few days of other sources (bioRxiv / medRxiv / journals), for UI tests.
Run after sandbox_server.py has made its copy:  .venv\\Scripts\\python.exe dev\\sandbox_ingest.py [days]"""
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from paperscroll import config  # noqa: E402

config.DB_PATH = Path(tempfile.gettempdir()) / "paperscroll-sandbox" / "copy.db"
from paperscroll import db, embed, sources  # noqa: E402

days = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 5
now = datetime.now(timezone.utc)
db.init()
if "--skip-ingest" not in sys.argv:
  print("bioRxiv neuroscience:", sources.ingest_rxiv("biorxiv", ["neuroscience", "bioinformatics"], now - timedelta(days=days), now))
  print("medRxiv:", sources.ingest_rxiv("medrxiv", ["health-informatics", "radiology-and-imaging"], now - timedelta(days=days), now))
  print("journals:", sources.ingest_journals(["S137773608", "S64187185", "S1336409049", "S4210213233", "S144620930"], now - timedelta(days=days * 3), now))
import threading  # noqa: E402
if "--skip-ingest" not in sys.argv:
    embed.embed_pending(threading.Event(), {})
    print("embedded")
st = {}
print("Europe PMC full texts found:", sources.resolve_fulltext(None, st), st.get("fulltext"))
