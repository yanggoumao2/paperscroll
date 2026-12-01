"""Check journal / conference papers use their arXiv versions (figure, full text, AI on PDF), on a COPY of a library.

PAPERSCROLL_DATA must point at a copy: this writes to the database (migration, venue tags, one small ingest).
Uses the network: OpenAlex (one venue, 30 days), arXiv (one HTML page, one PDF)."""
import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, __file__.rsplit("dev", 1)[0])
from paperscroll import ai, config, db, figures, fulltext, rank, sources  # noqa: E402

db.init()
con = db.connect()
cols = {r["name"] for r in con.execute("PRAGMA table_info(papers)")}
print("arxiv_id column:", "arxiv_id" in cols)
print("journal sources still marked synced:",
      [c for c in json.loads(con.execute("SELECT v FROM kv WHERE k='synced_src'").fetchone()["v"]) if c.startswith("journal.")])
con.close()

before = len(rank._outside_categories(db.connect()))
n = sources.tag_followed_venues()
after = len(rank._outside_categories(db.connect()))
print(f"venue tags from comments / venues: {n}; papers outside followed: {before} -> {after}")
con = db.connect()
for r in con.execute("SELECT id, categories, venue FROM papers WHERE id NOT LIKE '%:%' AND categories LIKE '%journal.%' LIMIT 5"):
    print("  ", r["id"], r["categories"], "|", r["venue"])
con.close()

now = datetime.now(timezone.utc)
got = sources.ingest_journals(["S199944782"], now - timedelta(days=30), now)   # TPAMI, last 30 days
con = db.connect()
q = con.execute("SELECT COUNT(*) n, SUM(arxiv_id IS NOT NULL) a FROM papers WHERE primary_cat='journal.S199944782'").fetchone()
print(f"TPAMI ingest saved/tagged {got}; TPAMI rows {q['n']}, with arXiv id {q['a']}")
row = con.execute("SELECT id, arxiv_id FROM papers WHERE arxiv_id IS NOT NULL ORDER BY published DESC LIMIT 1").fetchone()
con.close()
pid = row["id"]
print("sample:", pid, "->", row["arxiv_id"])


async def main():
    await figures.ensure([pid])
    con = db.connect()
    r = con.execute("SELECT fig_state, fig_url FROM papers WHERE id=?", (pid,)).fetchone()
    con.close()
    print("figure state", r["fig_state"], r["fig_url"])
    img = await figures.image_bytes(pid)
    print("card image bytes:", len(img or b""), "cached as", figures._stem(pid) + ".jpg")
    d = await fulltext.get(pid)
    print("full text source:", d.get("source"), "arxiv:", d.get("arxiv"), "html chars:", len(d.get("html") or ""))
    card = rank.cards_for([pid])[0]
    print("card fig:", card["fig"], "fig_page:", card["fig_page"], "pdf:", card["pdf_url"])
    data = await fulltext.pdf(pid)
    text, keys = ai.pdf_to_text(data)
    print("PDF text for AI:", len(text), "chars,", len(keys), "pages; starts:", text[:120].replace("\n", " "))

asyncio.run(main())
