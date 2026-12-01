"""The first figure of a paper, cut out of its PDF, for papers that have no HTML version with figure files (journal
and conference papers without an arXiv version).

How: find the caption "Figure 1" / "Fig. 1" at the start of a line (followed by ':' '.' or '|', so a mention such as
"Figure 1 shows" is not taken). The figure is the band above the caption up to the nearest line of body text (a long
line of normal-size text in the same column), or the top margin. Drawing objects cannot say where a figure is: a
LaTeX figure is one form object whose box is its whole clip area, often half the page. The band is rendered, its
white margins trimmed by pixels, and anything that does not look like a figure (too small, blank, mostly a paragraph)
gives None: the caller then shows the first page. CPU-bound and PDFium is not thread-safe: run it in the renderer
process (figures._render_isolated)."""
from __future__ import annotations

import io
import logging
import re

log = logging.getLogger("paperscroll.pdffig")

CAPTION = re.compile(r"(?:Figure|FIGURE|Fig\.|FIG\.)\s*1\s*[:.|]")
MAX_PAGES = 6        # Figure 1 is on one of the first pages


def _caption(textpage) -> tuple[int, int] | None:
    """(char index, length) of the first "Figure 1:" caption at the start of a line."""
    text = textpage.get_text_range() or ""
    for m in CAPTION.finditer(text):
        before = text[max(0, m.start() - 2):m.start()]
        if m.start() > 0 and before.strip() and not before.endswith(("\n", "\r")):
            continue   # not at the start of a line: a mention inside a sentence
        return m.start(), len(m.group(0))
    return None


def _lines(textpage) -> list[tuple[float, float, float, float, str]]:
    """Text segments as PDFium groups them (about one per line and column): (left, bottom, right, top, text)."""
    out = []
    for i in range(textpage.count_rects()):
        l, b, r, t = textpage.get_rect(i)
        if r > l and t > b:
            out.append((l, b, r, t, textpage.get_text_bounded(l, b, r, t) or ""))
    return out


def _authors(text: str) -> bool:
    """A line of author names ("Han Wang 1 2  Weijie Wang 1 3"): capitalised words with affiliation marks."""
    words = re.findall(r"[^\W\d_][\w'’.-]*", text)
    if len(words) < 2 or not re.search(r"[\d*†‡§]", text):
        return False
    caps = sum(1 for w in words if w[0].isupper())
    return caps >= 0.8 * len(words) and len(words) <= 16


def _rules(page) -> list[tuple[float, float, float, float]]:
    """Thin horizontal lines drawn on the page (rules under running heads, around a title, table rules)."""
    import pypdfium2.raw as pdfium_c
    out = []
    for obj in page.get_objects(max_depth=0):
        if obj.type != pdfium_c.FPDF_PAGEOBJ_PATH:
            continue
        try:
            l, b, r, t = obj.get_bounds() if hasattr(obj, "get_bounds") else obj.get_pos()
        except Exception:
            continue
        if t - b < 2.5 and r - l > 100:
            out.append((l, b, r, t))
    return out


def _rows(segs, x0: float, x1: float):
    """Segments inside [x0, x1] merged into rows (same baseline): (left, bottom, right, top, text, widest segment,
    covered width, segments)."""
    segs = sorted((x for x in segs if min(x[2], x1) - max(x[0], x0) > 0.8 * (x[2] - x[0])), key=lambda x: (x[1], x[0]))
    rows = []
    for l, b, r, t, text in segs:
        for row in rows:
            if min(row[3], t) - max(row[1], b) >= 0.5 * min(row[3] - row[1], t - b):   # overlapping: superscripts too
                row[0], row[1], row[2], row[3] = min(row[0], l), min(row[1], b), max(row[2], r), max(row[3], t)
                row[4].append((l, text)); row[5] = max(row[5], r - l); row[6] += r - l
                break
        else:
            rows.append([l, b, r, t, [(l, text)], r - l, r - l])
    return [(l, b, r, t, " ".join(x for _, x in sorted(parts)), wide, cov, len(parts))
            for l, b, r, t, parts, wide, cov in rows]


def _band(lines, cap, W: float, H: float, rules=(), first_page: bool = False):
    """(left, bottom, right, top) of the area above the caption that holds the figure, or None."""
    cl, cb, cr, ct = cap
    row = [x for x in lines if x[1] <= ct + 1 and x[3] >= cb - 1]   # the caption's first line
    cap_l = min((x[0] for x in row), default=cl)
    cap_r = max((x[2] for x in row if x[0] >= cl - 1), default=cl + 0.4 * W)
    # the caption's column (left / right half), or the full width when it crosses the middle; the drawing may be
    # narrower: white margins are trimmed by pixels later
    if cap_l < W * 0.45 and cap_r > W * 0.55:
        x0, x1 = 0.0, W
    elif cap_r <= W * 0.55:
        x0, x1 = 0.0, W * 0.5   # columns meet in the middle of the gutter
    else:
        x0, x1 = W * 0.5, W

    def stops(x0, x1):
        top, span = H - 40, x1 - x0
        for l, b, r, t, text, wide, cov, n in _rows(lines, x0, x1):
            if b < ct:
                continue
            body = (t - b) < 16 and (wide >= 0.4 * span or (cov >= 0.55 * span and n <= 4))   # a line of prose
            if body or (t - b) >= 15 or (first_page and _authors(text)):                # or a title, the authors
                top = min(top, b)   # the nearest one above the caption
        for l, b, r, t in rules:   # a rule across the column: under the running head, around the title
            if b > ct + 20 and min(r, x1) - max(l, x0) > 0.3 * span:
                top = min(top, b)
        return top
    top = stops(x0, x1)
    if x1 - x0 > 0.7 * W:   # full width, but prose beside the figure in one column: the figure is in the other one
        lt, rt = stops(0.0, W * 0.5), stops(W * 0.5, W)
        if lt - rt > 40:     # prose comes much closer to the caption on the right: the figure is on the left
            x1, top = W * 0.5, lt
        elif rt - lt > 40:
            x0, top = W * 0.5, rt
    if top - ct < 40:
        return None
    return x0, ct + 1, x1, top - 1


def _cut(im, top: bool, left: bool, right: bool) -> bool:
    """Does something drawn run into the given edges of the rendered band (more than a stray mark)?"""
    import numpy as np
    a = np.asarray(im.convert("L")) < 200
    h, w = a.shape
    k = max(2, int(min(h, w) * 0.004))
    if top and a[:k].any(axis=0).mean() > 0.03:
        return True
    if left and a[:, :k].any(axis=1).mean() > 0.05:
        return True
    return bool(right and a[:, -k:].any(axis=1).mean() > 0.05)


def _trim(im, gap: int):
    """Cut the white margins; None if (almost) nothing is drawn. From the bottom (the caption) up, stop at the first
    white gap taller than gap pixels: above it is something else (authors, a title, the end of a paragraph)."""
    from PIL import ImageOps
    g = ImageOps.invert(im.convert("L")).point(lambda p: 255 if p > 20 else 0)
    w, h = g.size
    import numpy as np
    rows = (np.asarray(g) > 0).any(axis=1).tolist()
    bottom = max((y for y in range(h) if rows[y]), default=None)
    if bottom is None:
        return None
    y, white = bottom, 0
    while y > 0:
        y -= 1
        white = white + 1 if not rows[y] else 0
        if white > gap:
            g = g.crop((0, y + white, w, h)); im = im.crop((0, y + white, w, h))
            break
    box = g.getbbox()
    if not box:
        return None
    pad = 8
    l, t, r, b = box
    return im.crop((max(0, l - pad), max(0, t - pad), min(im.width, r + pad), min(im.height, b + pad)))


def extract(data: bytes, width: int = 1280) -> bytes | None:
    """JPEG of Figure 1, or None."""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(data)
    try:
        for i in range(min(len(pdf), MAX_PAGES)):
            page = pdf[i]
            tp = page.get_textpage()
            try:
                cap = _caption(tp)
                if not cap:
                    continue
                W, H = page.get_size()
                band = _band(_lines(tp), tp.get_charbox(cap[0]), W, H, _rules(page), first_page=i == 0)
                if not band:
                    return None   # the caption is here but nothing above it (figure below the caption, or text)
                l, b, r, t = band
                scale = min(4.0, 2 * width / max(r - l, 1))
                im = page.render(scale=scale, crop=(l, b, W - r, H - t)).to_pil().convert("RGB")
                if _cut(im, top=True, left=l > 1, right=r < W - 1):
                    return None   # the band cuts through the drawing: it goes on beyond what was found
                im = _trim(im, int(24 * scale))   # 24 pt: more than the space inside a figure
                if im is None:
                    return None
                w_pt, h_pt = im.width / scale, im.height / scale
                if w_pt < 0.2 * W or h_pt < 40 or w_pt * h_pt < 0.03 * W * H:
                    return None
                im.thumbnail((width, width))
                out = io.BytesIO()
                im.save(out, "JPEG", quality=82, optimize=True)
                return out.getvalue()
            finally:
                tp.close()
                page.close()
        return None
    finally:
        pdf.close()
