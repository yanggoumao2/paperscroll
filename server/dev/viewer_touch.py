"""Figure viewer gestures with real touch events: pinch zoom, drag, double tap, tap beside to close.
promo venv python server/dev/viewer_touch.py BASE OUTDIR"""
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

base, out = sys.argv[1].rstrip("/"), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Mobile Safari/537.36"
ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)


with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge")
    ctx = b.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=2, user_agent=UA, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    cdp = ctx.new_cdp_session(pg)
    pg.goto(base + "/"); pg.wait_for_selector(".card:not(.skeleton) h2", timeout=120000); time.sleep(2)
    pg.wait_for_function("[...document.querySelectorAll('.plate img')].some(i => i.complete && i.naturalWidth > 0)", timeout=90000)
    src = pg.evaluate("[...document.querySelectorAll('.plate img')].find(i => i.complete && i.naturalWidth > 0).src")
    pg.evaluate("(s) => window.psApp.openViewer(s)", src); time.sleep(1.2)

    def tf():
        t = pg.evaluate("getComputedStyle(document.querySelector('#viewer img')).transform")
        m = re.findall(r"-?[\d.]+", t)
        return (float(m[0]), float(m[4]), float(m[5])) if len(m) >= 6 else (1.0, 0.0, 0.0)

    def touch(kind, pts):
        cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": x, "y": y, "id": i} for i, (x, y) in enumerate(pts)]})

    z0 = tf()
    check("viewer open, figure fitted", not pg.evaluate("document.querySelector('#viewer').classList.contains('hidden')") and abs(z0[0] - 1) < 0.01, z0)
    # pinch out around the middle of the screen
    touch("touchStart", [(150, 390), (210, 390)])
    for k in range(1, 11):
        touch("touchMove", [(150 - 9 * k, 390), (210 + 9 * k, 390)]); time.sleep(0.02)
    touch("touchEnd", [])
    time.sleep(0.3)
    z1 = tf()
    check("two fingers zoom in", z1[0] > 2.2, f"scale {z1[0]:.2f}")
    pg.screenshot(path=str(out / "viewer_pinch.png"))
    # one finger drag
    touch("touchStart", [(180, 390)])
    for k in range(1, 9):
        touch("touchMove", [(180 - 12 * k, 390 + 4 * k)]); time.sleep(0.02)
    touch("touchEnd", [])
    time.sleep(0.3)
    z2 = tf()
    check("one finger drags the zoomed figure", abs(z2[1] - z1[1]) > 40, f"x {z1[1]:.0f} -> {z2[1]:.0f}")
    # double tap: back to the whole figure
    for _ in range(2):
        touch("touchStart", [(180, 390)]); touch("touchEnd", []); time.sleep(0.12)
    time.sleep(0.5)
    z3 = tf()
    check("double tap zooms back out", abs(z3[0] - 1) < 0.01, f"scale {z3[0]:.2f}")
    # double tap again: zoom in at the tap
    for _ in range(2):
        touch("touchStart", [(120, 390)]); touch("touchEnd", []); time.sleep(0.12)
    time.sleep(0.5)
    check("double tap zooms in", tf()[0] > 2, f"scale {tf()[0]:.2f}")
    for _ in range(2):
        touch("touchStart", [(120, 390)]); touch("touchEnd", []); time.sleep(0.12)
    time.sleep(0.5)
    # tap beside the figure closes
    r = pg.evaluate("(() => { const b = document.querySelector('#viewer img').getBoundingClientRect(); return [b.top, b.bottom]; })()")
    y = max(20, r[0] - 40) if r[0] > 60 else min(760, r[1] + 40)
    touch("touchStart", [(180, y)]); touch("touchEnd", []); time.sleep(0.6)
    check("tap beside the figure closes", pg.evaluate("document.querySelector('#viewer').classList.contains('hidden')"), f"tapped at y={y:.0f}, figure {r[0]:.0f}-{r[1]:.0f}")
    print("ALL PASS" if ok else "SOME FAILED")
    b.close()
