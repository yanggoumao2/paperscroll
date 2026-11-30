"""How long the phone sees nothing: first paint, masthead, first card, on a slow link (Tailscale relay-like),
cold (first start after an update) and warm (normal start). Also bytes transferred and request count.
promo venv python server/dev/startup_net.py BASE [latency_ms] [kbps]"""
import sys
import time

from playwright.sync_api import sync_playwright

base = sys.argv[1].rstrip("/")
lat = int(sys.argv[2]) if len(sys.argv) > 2 else 300
kbps = int(sys.argv[3]) if len(sys.argv) > 3 else 1500
UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Mobile Safari/537.36"
PROBE = """() => new Promise(res => {
  const t0 = performance.timeOrigin, out = {};
  const fp = performance.getEntriesByType('paint').find(e => e.name === 'first-contentful-paint');
  out.fcp = fp ? Math.round(fp.startTime) : null;
  res(out);
})"""
with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge")
    ctx = b.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=2, user_agent=UA, is_mobile=True, has_touch=True)
    pg = ctx.new_page()
    cdp = ctx.new_cdp_session(pg)
    cdp.send("Network.enable")
    cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": lat, "downloadThroughput": kbps * 125, "uploadThroughput": kbps * 125})
    stats = {"bytes": 0, "reqs": 0, "cached": 0}
    def on_resp(r):
        stats["reqs"] += 1
        try:
            if r.request.resource_type in ("document", "stylesheet", "script", "font", "fetch", "xhr"):
                stats["bytes"] += int(r.headers.get("content-length") or 0)
        except Exception:
            pass
    cdp.on("Network.responseReceived", lambda e: (stats.__setitem__("reqs", stats["reqs"] + 1),
            stats.__setitem__("cached", stats["cached"] + (1 if e["response"].get("fromDiskCache") or e["response"].get("status") == 304 else 0))))
    cdp.on("Network.loadingFinished", lambda e: stats.__setitem__("bytes", stats["bytes"] + int(e.get("encodedDataLength") or 0)))
    for run in ("cold", "warm"):
        if run == "warm":   # let the first page finish its pictures, then start again in a new tab (same cache)
            time.sleep(20)
            pg.close()
            pg = ctx.new_page()
            cdp = ctx.new_cdp_session(pg)
            cdp.send("Network.enable")
            cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": lat, "downloadThroughput": kbps * 125, "uploadThroughput": kbps * 125})
            cdp.on("Network.responseReceived", lambda e: (stats.__setitem__("reqs", stats["reqs"] + 1),
                    stats.__setitem__("cached", stats["cached"] + (1 if e["response"].get("fromDiskCache") or e["response"].get("status") == 304 else 0))))
            cdp.on("Network.loadingFinished", lambda e: stats.__setitem__("bytes", stats["bytes"] + int(e.get("encodedDataLength") or 0)))
        for k in stats: stats[k] = 0
        t0 = time.time()
        pg.goto(base + "/", wait_until="commit")
        marks = {}
        while time.time() - t0 < 90:
            st = pg.evaluate("""() => ({
              mast: !!(document.querySelector('.masthead') && getComputedStyle(document.querySelector('.masthead')).position === 'absolute'),
              splash: !!document.querySelector('#boot-splash:not(.gone)'),
              skel: !!document.querySelector('.card.skeleton'),
              card: !!document.querySelector('.card:not(.skeleton) h2'),
              text: (document.querySelector('#boot-splash .bs-msg') || {}).textContent || ''})""")
            now = round(time.time() - t0, 2)
            for k in ("splash", "mast", "skel", "card"):
                if st[k] and k not in marks:
                    marks[k] = now
            if st["card"]:
                break
            time.sleep(0.05)
        fcp = pg.evaluate(PROBE)["fcp"]
        print(f"{run}: first paint {fcp / 1000 if fcp else None}s, splash {marks.get('splash')}, masthead styled {marks.get('mast')}, "
              f"skeleton {marks.get('skel')}, first card {marks.get('card')}s | {stats['reqs']} responses ({stats['cached']} cached/304), "
              f"{stats['bytes'] / 1024:.0f} KB over the wire")
    b.close()
