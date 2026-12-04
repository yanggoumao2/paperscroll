"""Screenshots of the 风向 page on a COPY of the library (dev/sandbox_server.py, port 8799).

Start:   PAPERSCROLL_DATA=<data folder> python server/dev/trends_shots.py serve      (keeps running)
Then:    python server/dev/trends_shots.py shoot <out folder>
`serve` adds /__trends?w=412&dark=0: the app in a frame of that width, switched to the 风向 tab. The sandbox's
access token (from its copied config) is passed as ?t=, which the server turns into a cookie; it is never printed.
`shoot` computes the trends in the sandbox (if not done yet) and saves phone / desktop, light / dark PNGs.
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))

import json
import subprocess
import sys
import time
import urllib.request

B = "http://127.0.0.1:8799"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def serve():
    import uvicorn
    from starlette.responses import HTMLResponse
    from starlette.routing import Route
    run = uvicorn.run

    def frame(req):
        w = int(req.query_params.get("w", "412"))
        h = int(req.query_params.get("h", "892"))
        theme = "night" if req.query_params.get("dark") == "1" else "paper"
        resp = HTMLResponse(
            f'<body style="margin:0"><script>localStorage.setItem("ps.theme",{json.dumps(json.dumps(theme))})</script>'
            f'<iframe id="f" src="/" style="width:{w}px;height:{h}px;border:0;display:block"></iframe>'
            '<script>f.onload=()=>setTimeout(()=>{const d=f.contentDocument;d.querySelector("[data-view=trends]").click();'
            '},2500)</script></body>')
        return resp   # the server's auth middleware turns ?t= into the cookie the frame then uses

    def patched(app, **kw):
        app.router.routes.insert(0, Route("/__trends", frame))
        run(app, **kw)
    uvicorn.run = patched
    from dev import sandbox_server   # noqa: E402  (server/ is on sys.path)
    sandbox_server.main()


def _token() -> str:
    import tempfile
    cfg = _pl.Path(tempfile.gettempdir()) / "paperscroll-sandbox" / "config.json"
    return json.loads(cfg.read_text(encoding="utf-8"))["access_token"]


def call(path, body=None):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None,
                                 method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json", "x-paperscroll-token": _token()})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def shoot(out: str):
    o = _pl.Path(out); o.mkdir(parents=True, exist_ok=True)
    v = call("/api/trends")
    if not v["result"]:
        call("/api/trends/refresh", {"scope": None})
    while call("/api/trends")["status"]["state"] == "running":
        time.sleep(5)
    v = call("/api/trends")
    print("status", v["status"], "scope", (v["result"] or {}).get("scope"))
    for name, w, h, dark in (("phone_light", 412, 1500, 0), ("phone_dark", 412, 892, 1), ("desktop_light", 1280, 900, 0)):
        prof = o / f"edge-profile-{name}-{int(time.time())}"   # a fresh profile each time: no cookie from an earlier run
        f = o / f"trends_{name}.png"
        subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={prof}",
                        f"--window-size={w},{h}", "--force-device-scale-factor=1", "--virtual-time-budget=15000",
                        f"--screenshot={f}", f"{B}/__trends?w={w}&h={h}&dark={dark}&t={_token()}"], timeout=120, capture_output=True)
        print(f, f.exists())


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        serve()
    else:
        shoot(sys.argv[2])
