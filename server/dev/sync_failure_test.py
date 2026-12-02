"""A sync whose arXiv fetch fails: the other sources still run, the error is reported, a retry is scheduled, and
arXiv is fetched again on the retry. Offline: arXiv points at a closed local port, the other steps are stubbed.
Run: .venv\\Scripts\\python.exe dev\\sync_failure_test.py"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["PAPERSCROLL_DATA"] = tempfile.mkdtemp(prefix="ps-syncfail-")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from paperscroll import arxiv, config, db, embed, enrich, jobs, openalex, sources, storage  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)


db.init()
cfg = config.load()
cfg["categories"] = ["cs.RO", "journal.S137773608"]
config.save(cfg)

calls = {"others": 0, "embed": 0}


def fake_others(*a, **k):   # the journal fetch works
    calls["others"] += 1
    db.kv_set("synced_src", json.dumps(["journal.S137773608"]))
    return 0


sources.ingest_all = fake_others
sources.tag_followed_venues = lambda: None
sources.resolve_fulltext = sources.refresh_affiliations = lambda *a, **k: 0
embed.embed_pending = lambda *a, **k: calls.__setitem__("embed", calls["embed"] + 1) or 0
embed.INDEX.reload = lambda: None
openalex.enrich_pending = enrich.enrich_pending = lambda *a, **k: 0
storage.housekeeping = lambda: None
arxiv.time.sleep = lambda s: None              # skip the retry back-off
arxiv.API = "http://127.0.0.1:9/api/query"     # nothing listens: connection refused

t = time.time()
jobs.run_pipeline()
s = jobs.STATUS
check("arXiv failure does not stop the other sources", calls["others"] == 1 and calls["embed"] == 1, str(calls))
check("state is error, step cleared", s["state"] == "error" and s["step"] == "", f'{s["state"]!r} {s["step"]!r}')
check("error names arXiv and the cause", "arXiv" in (s["last_error"] or "") and "export.arxiv.org" in s["last_error"],
      s["last_error"])
check("a retry is scheduled in about 10 min", jobs._retry_at and 590 < jobs._retry_at - t < 700 and s["retry_at"],
      str(s["retry_at"]))
check("cs.RO not marked synced", "cs.RO" not in json.loads(db.kv_get("synced_cats") or "[]"))
check("failed in seconds, not minutes", time.time() - t < 60, f"{time.time() - t:.1f} s")

jobs.run_pipeline()
check("second failure backs off to 20 min", jobs._retry_at and 1190 < jobs._retry_at - time.time() < 1300)

# arXiv reachable again: the retry fetches the window for the never-synced category
got = []
arxiv.ingest = lambda cats, since, until=None, progress=None: got.append(cats) or 0
jobs.run_pipeline()
check("retry backfills cs.RO", got == [["cs.RO"]], str(got))
check("state idle, retry cleared", s["state"] == "idle" and jobs._retry_at is None and s["retry_at"] is None,
      f'{s["state"]} {s["retry_at"]}')
check("cs.RO now synced", "cs.RO" in json.loads(db.kv_get("synced_cats") or "[]"))

# the sync button: status turns to running at once
jobs.trigger()
check("trigger shows running immediately", s["state"] == "running")
time.sleep(1)

print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
