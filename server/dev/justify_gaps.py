"""Measure word gaps in justified text at phone width (close-reading sheet).
    promo venv python server/dev/justify_gaps.py BASE [WIDTH]
For each CSS variant prints, over all non-final lines of several abstracts: median / p95 / max word gap as a multiple
of a normal space, and the share of lines whose gap exceeds 1.6x and 2x a normal space."""
import json
import sys
import time

from playwright.sync_api import sync_playwright

base = sys.argv[1].rstrip("/")
width = int(sys.argv[2]) if len(sys.argv) > 2 else 360
UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Mobile Safari/537.36"
VARIANTS = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {
    "left": "text-align:left",
    "justify": "text-align:justify; text-justify:inter-word|6",
    "kp": "{}|6",
}
MEASURE = r"""(css) => {
  const el = document.querySelector('.sheet .abs');
  if (css) el.style.cssText = css;
  const cs = getComputedStyle(el);
  const cv = document.createElement('canvas').getContext('2d'); cv.font = cs.font;
  const space = cv.measureText(' ').width + parseFloat(cs.wordSpacing || 0);
  // every rendered space between words, as laid out (justification included); spaces at line ends are skipped
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); const sp = [], words = [];
  for (let n; (n = walker.nextNode());) {
    const re = /\s|\S+/g; let m;
    while ((m = re.exec(n.data))) { const r = document.createRange(); r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length);
      const rs = [...r.getClientRects()].filter(b => b.width > 0);
      if (/\s/.test(m[0])) { if (rs.length === 1) sp.push(rs[0]); } else words.push(...rs); }
  }
  const lines = []; for (const b of words) { const L = lines.find(l => Math.abs(l.top - b.top) < 3); L ? L.w.push(b) : lines.push({top: b.top, w: [b], s: []}); }
  for (const b of sp) { const L = lines.find(l => Math.abs(l.top - b.top) < 3); if (L) L.s.push(b); }
  lines.sort((a, b) => a.top - b.top); const out = [];
  for (const l of lines.slice(0, -1)) {
    const right = Math.max(...l.w.map(b => b.right));
    const gs = l.s.filter(b => b.right <= right - 0.5).map(b => b.width);
    if (gs.length) out.push([Math.max(...gs) / space, Math.min(...gs) / space]);
  }
  const right = el.getBoundingClientRect().right; let over = 0; for (const b of words) over = Math.max(over, b.right - right);
  return {gaps: out, font: cs.fontSize, w: el.clientWidth, over};
}"""
with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge")
    ctx = b.new_context(viewport={"width": width, "height": 780}, device_scale_factor=3, user_agent=UA, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    pg.goto(base + "/"); pg.wait_for_selector(".card:not(.skeleton) h2", timeout=90000); time.sleep(2)
    pg.click(".card.in .actions [data-act=detail]"); time.sleep(1.2)
    feed = pg.evaluate("fetch('/api/feed',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({n:12})}).then(r=>r.json())")
    items = feed["cards"]
    abstracts = [c.get("abstract") for c in items if isinstance(c, dict) and c.get("abstract")][:12]
    for name, css in VARIANTS.items():
        css, _, hy_min = css.partition("|"); hy_min = int(hy_min or 0)   # "css|6" = soft hyphens as the app inserts them
        allg, kp, over = [], 0, 0.0
        for a in abstracts:
            pg.evaluate("""([t, n]) => { const h = n ? window.createHyphenator(window.hyphenationPatternsEnUs, {hyphenChar: '\\u00AD', minWordLength: n}) : (s) => s;
                const el = document.querySelector('.sheet .abs'); el.style.cssText = ''; window.psJustify && window.psJustify.restore(el);
                el.textContent = h(t); }""", [a, hy_min])
            if name.startswith("kp"):   # what the app does on phones: justify.js
                ok, err = pg.evaluate("""async (o) => { const el = document.querySelector('.sheet .abs'); const O = window.psJustify.opts; window.__jdef = window.__jdef || {...O}; Object.assign(O, window.__jdef, o); el._jerr = '';
                    await window.psJustify.apply(el); return [el.classList.contains('kp') ? 1 : 0, el._jerr]; }""", json.loads(css or "{}"))
                kp += ok
                if not ok: print("   fallback:", err, "|", a[:90])
            r = pg.evaluate(MEASURE, "" if name.startswith("kp") else css); allg += r["gaps"]; over = max(over, r["over"])
        n = len(allg); mx = sorted(g[0] for g in allg); mn = sorted(g[1] for g in allg)
        q = lambda a, f: a[min(n - 1, int(f * n))]
        print(f"{name:12s} lines={n}  widest gap: median={q(mx, .5):.2f} p95={q(mx, .95):.2f} max={mx[-1]:.2f} >1.6x={sum(g > 1.6 for g in mx) / n:.0%} >2x={sum(g > 2 for g in mx) / n:.0%}"
              f"  narrowest gap: p5={q(mn, .05):.2f} min={mn[0]:.2f} <0.85x={sum(g < .85 for g in mn) / n:.0%}  overflow={over:.1f}px"
              + (f" kp={kp}/{len(abstracts)}" if name.startswith("kp") else ""))
    b.close()
