"""Show what pdffig sees on the page with the "Figure 1" caption of one PDF (a URL, a file, or a library paper id
with the database path as the second argument)."""
import sqlite3
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pypdfium2 as pdfium  # noqa: E402
from paperscroll import pdffig  # noqa: E402

src = sys.argv[1]
if ":" in src and not src.startswith("http") and len(sys.argv) > 2:
    src = sqlite3.connect(f"file:{sys.argv[2]}?mode=ro", uri=True).execute(
        "SELECT pdf_link FROM papers WHERE id=?", (src,)).fetchone()[0]
data = httpx.get(src, follow_redirects=True, timeout=60).content if src.startswith("http") else open(src, "rb").read()
pdf = pdfium.PdfDocument(data)
for i in range(min(pdffig.MAX_PAGES, len(pdf))):
    page = pdf[i]; tp = page.get_textpage(); W, H = page.get_size()
    cap = pdffig._caption(tp)
    if not cap:
        continue
    cb = tp.get_charbox(cap[0])
    lines = pdffig._lines(tp)
    print(f"page {i + 1} {W:.0f}x{H:.0f} caption at {[round(v) for v in cb]}")
    for l, b, r, t, text in sorted(lines, key=lambda x: x[1]):
        if b >= cb[3] - 2 and b < cb[3] + 300:
            print(f"   line {l:4.0f}-{r:4.0f} y{b:4.0f}-{t:4.0f} h{t - b:4.1f} {'AUTH' if pdffig._authors(text) else '    '} {text[:60]!r}")
    print("  rules", [tuple(round(v) for v in x) for x in pdffig._rules(page)])
    print("  band", pdffig._band(lines, cb, W, H, pdffig._rules(page), first_page=i == 0))
    break
try:
    print("extract:", bool(pdffig.extract(data)))
except Exception as ex:
    import traceback; traceback.print_exc()
