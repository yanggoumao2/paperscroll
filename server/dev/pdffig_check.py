"""Try pdffig.extract on journal / conference papers without an arXiv version and make contact sheets to look at.

usage: python dev/pdffig_check.py <library db> <out dir> [n]
Reads the database only; downloads the PDFs (OpenAlex's open-access links). Every result must be looked at:
sheet_*.jpg shows each crop with its id, and "-" where the first page would be used instead."""
import io
import sqlite3
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from paperscroll import pdffig  # noqa: E402

db, out, n = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 50
out.mkdir(parents=True, exist_ok=True)
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
rows = con.execute("SELECT id, pdf_link FROM papers WHERE source='journal' AND arxiv_id IS NULL AND pdf_link != '' "
                   "AND pdf_link NOT LIKE '%arxiv.org%' ORDER BY substr(id, -4) LIMIT ?", (n,)).fetchall()
got, results = 0, []
with httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": "paperscroll/0.1"}) as c:
    for pid, url in rows:
        cache = Path(out.parent / "pdffig_pdfs") / (pid.replace(":", "_").replace("/", "_") + ".pdf")
        if cache.exists():
            data = cache.read_bytes()
        else:
            try:
                r = c.get(url)
                data = r.content if r.status_code == 200 and r.content.startswith(b"%PDF") else None
            except Exception:
                data = None
            if data:
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_bytes(data)
        if not data:
            results.append((pid, "nopdf", None)); continue
        t = time.time()
        try:
            img = pdffig.extract(data)
        except Exception as ex:
            img = None; print(pid, "error", repr(ex))
        dt = time.time() - t
        results.append((pid, "fig" if img else "page", img))
        got += bool(img)
        print(f"{pid[:50]:50s} {'fig ' if img else 'page'} {dt:.2f}s")

from PIL import Image, ImageDraw  # noqa: E402
tiles = [(pid, img) for pid, k, img in results if k != "nopdf"]
for s in range(0, len(tiles), 12):
    sheet = Image.new("RGB", (4 * 420, 3 * 360), "white")
    d = ImageDraw.Draw(sheet)
    for j, (pid, img) in enumerate(tiles[s:s + 12]):
        x, y = (j % 4) * 420, (j // 4) * 360
        if img:
            im = Image.open(io.BytesIO(img)); im.thumbnail((410, 330)); sheet.paste(im, (x + 5, y + 22))
        else:
            d.text((x + 180, y + 170), "-", fill="red")
        d.text((x + 5, y + 5), f"{s + j}: {pid[-30:]}", fill="black")
        d.rectangle([x, y, x + 419, y + 359], outline="gray")
    sheet.save(out / f"sheet_{s // 12}.jpg", quality=85)
nopdf = sum(1 for _, k, _ in results if k == "nopdf")
print(f"PDFs {len(rows) - nopdf}/{len(rows)}; figure cut out {got}; first page {len(rows) - nopdf - got}")
