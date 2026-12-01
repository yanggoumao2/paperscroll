"""PaperScroll desktop app.

Runs the PaperScroll server in the background, shows an icon in the system tray and shows the interface in its own
window (pywebview: WebView2 on Windows, WKWebView on macOS). Without a usable web view it falls back to an
Edge/Chrome "app" window or the default browser. Everything a user would otherwise set up by hand
is done here: the data folder, listening on the local network, pairing, Tailscale forwarding, start at login.

    PaperScroll.exe                 start (or, if already running, just open the window)
    PaperScroll.exe --background    start without opening a window (used at login)

Run from source:  python desktop/paperscroll_desktop.py
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import multiprocessing

# the PDF renderer runs in a helper process (server/paperscroll/figures.py); in the frozen app that process is this
# exe started again, and freeze_support() turns it into the worker before anything else happens
multiprocessing.freeze_support()

APP = "PaperScroll"
if sys.platform.startswith("linux"):
    os.environ.setdefault("PYSTRAY_BACKEND", "xorg")
FROZEN = getattr(sys, "frozen", False)
BASE = Path(getattr(sys, "_MEIPASS", "")) if FROZEN else Path(__file__).resolve().parents[1]
RELEASES = "https://github.com/yanggoumao2/paperscroll/releases/latest"


def data_dir() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / APP
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "paperscroll"


os.environ.setdefault("PAPERSCROLL_DATA", str(data_dir()))
os.environ.setdefault("PAPERSCROLL_WEB", str(BASE / "web"))
os.environ.setdefault("HF_HOME", str(Path(os.environ["PAPERSCROLL_DATA"]) / "hf"))
if not FROZEN:
    sys.path.insert(0, str(BASE / "server"))

from paperscroll import __version__, auth, config  # noqa: E402

config.DATA.mkdir(parents=True, exist_ok=True)
if sys.stdout is None or sys.stderr is None:   # windowed build: no console
    _out = open(config.DATA / "desktop-console.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _out
    sys.stderr = sys.stderr or _out
    import faulthandler
    faulthandler.enable(_out)   # a crash in native code (ONNX runtime, tray) still leaves a trace
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                    handlers=[logging.handlers.RotatingFileHandler(config.LOG_PATH, maxBytes=2_000_000, backupCount=3,
                                                                   encoding="utf-8")])
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("paperscroll.desktop")


# ------------------------------------------------------------------ first run and the server

def first_run_config() -> dict:
    """Desktop defaults: phones on the same Wi-Fi can reach it (pairing required), Tailscale is used if present."""
    new = not config.CONFIG_PATH.exists()
    cfg = config.load()
    if new:
        cfg.update(host="0.0.0.0", auto_tailscale=True)
        config.save(cfg)
    return cfg


def ping(port: int) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=2) as r:
            d = json.loads(r.read())
            return d if d.get("app") == "paperscroll" else None
    except Exception:
        return None


def port_free(host: str, port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform != "win32":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def pick_port(cfg: dict) -> int:
    port = int(cfg.get("port", 8765))
    if port_free(cfg["host"], port):
        return port
    for p in range(8767, 8800):
        if port_free(cfg["host"], p):
            cfg["port"] = p
            config.save(cfg)
            log.info("port %s busy, using %s", port, p)
            return p
    raise SystemExit("no free port")


def start_server(cfg: dict, port: int):
    import uvicorn
    from paperscroll.main import app
    server = uvicorn.Server(uvicorn.Config(app, host=cfg["host"], port=port, log_level="warning", log_config=None))
    t = threading.Thread(target=server.run, name="server", daemon=True)
    t.start()
    for _ in range(1800):   # up to 3 min while the server thread is alive (a slow disk at login, a large library)
        if server.started or not t.is_alive():
            break
        time.sleep(0.1)
    return server, t


# ------------------------------------------------------------------ window

def local_url(port: int, frag: str = "") -> str:
    return f"http://127.0.0.1:{port}/?t={auth.token()}{frag}"


def _browser_app() -> list[str] | None:
    """A Chromium browser that can open a page as a plain app window (fallback only)."""
    if sys.platform == "win32":
        for root in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
            for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
                if root and (Path(root) / rel).exists():
                    return [str(Path(root) / rel)]
        return None
    if sys.platform == "darwin":
        for app in ("Google Chrome", "Microsoft Edge", "Chromium"):
            exe = Path(f"/Applications/{app}.app/Contents/MacOS/{app}")
            if exe.exists():
                return [str(exe)]
        return None
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
        if shutil.which(name):
            return [shutil.which(name)]
    return None


def open_in_browser(port: int, frag: str = "") -> None:
    url = local_url(port, frag)
    exe = _browser_app()
    if exe:
        try:
            subprocess.Popen(exe + [f"--app={url}", "--no-first-run", "--no-default-browser-check"])
            return
        except OSError:
            pass
    webbrowser.open(url)


def webview_available() -> bool:
    """pywebview with a modern engine (WebView2 on Windows). PAPERSCROLL_BROWSER_WINDOW=1 forces the fallback."""
    if os.environ.get("PAPERSCROLL_BROWSER_WINDOW") == "1":
        return False
    try:
        import webview  # noqa: F401
        if sys.platform == "win32":
            from webview.platforms.winforms import _is_chromium
            if not _is_chromium():
                log.warning("WebView2 runtime not found; using a browser window")
                return False
        return True
    except Exception:
        log.exception("pywebview unavailable; using a browser window")
        return False


class DesktopApi:
    """Called from the page as window.pywebview.api.* (web/app.js)."""

    def __init__(self):
        self._window = None   # underscore: pywebview does not expose it to the page
        self._on_update_started = None

    def save_file(self, name: str, text: str) -> bool:
        import webview
        r = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name)
        if not r:
            return False
        path = r if isinstance(r, str) else r[0]
        Path(path).write_text(text, encoding="utf-8")
        return True

    def open_url(self, url: str) -> None:
        if str(url).startswith(("http://", "https://")):
            webbrowser.open(url)

    def check_update(self) -> dict:
        rel = latest_release()
        if not rel:
            return {"current": __version__, "error": "连不上 GitHub，稍后再试"}
        return {"current": __version__, "latest": rel["tag"], "newer": rel["newer"],
                "can_install": bool(rel["installer"]) and sys.platform == "win32" and FROZEN}

    def update_now(self) -> dict:
        err = install_update(self._on_update_started)
        return {"ok": err is None, "error": err}

    def update_progress(self) -> dict:
        return dict(UPDATE)

    # Tailscale set-up, only from this window (a paired phone cannot make the computer sign in to anything)
    def tailscale_login(self) -> dict:
        from paperscroll import connect
        r = connect.tailscale_login()
        if r.get("url"):
            webbrowser.open(r["url"])
        return r

    def tailscale_enable(self) -> dict:
        from paperscroll import config as cfgmod, connect
        cfg = cfgmod.load()
        if not cfg.get("auto_tailscale"):
            cfg["auto_tailscale"] = True
            cfgmod.save(cfg)
        res = connect.auto_tailscale()
        return {"result": res, "error": connect.LAST_SERVE_ERROR}


class NativeWindow:
    """Own the desktop window and route explicit quits to the server shutdown."""

    def __init__(self, port: int, background: bool):
        import webview
        self.port, self.quitting, self.hinted, self.minimized = port, False, False, False
        self.on_hide = None
        # hidden in the tray, the page is unloaded after a while: the web view's renderer (feed, pictures, PDFs)
        # otherwise holds several hundred MB the whole time. It loads again when the window is shown.
        self.blank, self.hidden_at = background, 0.0
        self.has_tray = True
        self.api = DesktopApi()
        self.win = webview.create_window(APP, "about:blank" if background else local_url(port), js_api=self.api, width=1180, height=900,
                                         min_size=(420, 560), hidden=background, background_color="#F2EDE3",
                                         text_select=True)
        self.api._window = self.win
        self.win.events.closing += self._closing
        self.win.events.minimized += lambda: setattr(self, "minimized", True)
        self.win.events.restored += lambda: setattr(self, "minimized", False)
        self.win.events.maximized += lambda: setattr(self, "minimized", False)

    def _closing(self):
        if self.quitting or (not self.has_tray and sys.platform != "darwin"):
            return True
        threading.Thread(target=self.win.hide, daemon=True).start()
        self._unload_later()
        if not self.hinted and self.on_hide:
            self.hinted = True
            self.on_hide()
        return False

    UNLOAD_AFTER = 60   # seconds hidden

    def _unload_later(self) -> None:
        import time
        self.hidden_at = at = time.time()

        def unload():
            if self.hidden_at == at and not self.quitting:   # still hidden since then
                try:
                    self.win.load_url("about:blank")
                    self.blank = True
                except Exception:
                    log.exception("unloading the hidden page failed")
        t = threading.Timer(self.UNLOAD_AFTER, unload)
        t.daemon = True
        t.start()

    def show(self, frag: str = "") -> None:
        self.hidden_at = 0.0
        if frag or self.blank:
            self.blank = False
            self.win.load_url(local_url(self.port, frag))
        self.win.show()
        if self.minimized:
            self.win.restore()

    def quit(self) -> None:
        self.quitting = True
        self.win.destroy()

    def _hook_macos_quit(self, on_terminate) -> None:
        """⌘Q, Dock → Quit, log out and shut down reach the app delegate, not the window: stop the server there.

        pywebview has no public hook for this, so its (internal) Cocoa delegate class is subclassed; the build pins
        pywebview (desktop/build.sh). If a future pywebview no longer has it, skip the hook instead of failing to
        start: ⌘Q then only hides the window and the tray's 退出 still quits."""
        try:
            from AppKit import NSTerminateNow
            from webview.platforms.cocoa import BrowserView
            base = getattr(BrowserView, "AppDelegate", None)
            if base is None or not hasattr(base, "applicationShouldTerminate_") \
                    or getattr(BrowserView, "_shared_app_delegate", None) is not None:
                raise RuntimeError("pywebview's Cocoa app delegate is not where it used to be")
        except Exception:
            log.exception("macOS quit hook unavailable; use the menu bar icon → 退出 to quit")
            return
        window = self

        class PaperScrollAppDelegate(base):
            def applicationShouldTerminate_(self, app):
                # Stop the server here, then let AppKit terminate. Cancelling instead would also cancel a log out
                # or shut down that asked the app to quit.
                on_terminate()
                return NSTerminateNow

            def applicationShouldHandleReopen_hasVisibleWindows_(self, app, has_visible_windows):
                if not has_visible_windows and not window.quitting:
                    window.show()
                return True

        BrowserView.AppDelegate = PaperScrollAppDelegate   # pywebview creates it when it opens the first window

    def run(self, on_terminate) -> None:
        import webview
        if sys.platform == "darwin":
            self._hook_macos_quit(on_terminate)
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        ico = BASE / "desktop" / ("icon.ico" if sys.platform == "win32" else "icon.png")
        if sys.platform == "win32":   # WebView2: keep the window's own HTTP cache small (it grew to 70 MB)
            from paperscroll import storage
            extra = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "")
            if "--disk-cache-size" not in extra:
                os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (extra + f" --disk-cache-size={storage.WEBVIEW_CACHE}").strip()
        webview.start(private_mode=False, storage_path=str(config.DATA / "webview"),
                      icon=str(ico) if ico.exists() else None)


SHOW_ROUTE = "/api/desktop/show"


def add_show_route(app, handler) -> None:
    """A second launch asks the running instance to show its window (token required, like every API call)."""
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    async def show(request):   # plain Starlette route: no FastAPI annotations to resolve
        try:
            frag = (await request.json()).get("frag", "")
        except Exception:
            frag = ""
        threading.Thread(target=handler, args=(frag,), daemon=True).start()
        return JSONResponse({"ok": True})
    app.router.routes.insert(0, Route(SHOW_ROUTE, show, methods=["POST"]))   # before the static mount at "/"


def ask_running_to_show(port: int) -> bool:
    if sys.platform == "win32":   # this launch came from the user, so it may hand the foreground to the running one
        try:
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)   # ASFW_ANY
        except Exception:
            pass
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}{SHOW_ROUTE}", data=b"{}", method="POST",
                                     headers={auth.HEADER: auth.token(), "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


# ------------------------------------------------------------------ start at login

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _launch_cmd() -> str:
    if FROZEN:
        return f'"{sys.executable}" --background'
    pyw = Path(sys.executable).with_name("pythonw.exe")
    return f'"{pyw if pyw.exists() else sys.executable}" "{Path(__file__).resolve()}" --background'


def autostart_enabled() -> bool:
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.QueryValueEx(k, APP)
                return True
        except OSError:
            return False
    return _autostart_file().exists()


def _autostart_file() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "LaunchAgents" / "org.kunyu.paperscroll.plist"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / "paperscroll.desktop"


def set_autostart(on: bool) -> None:
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, APP, 0, winreg.REG_SZ, _launch_cmd())
            else:
                try:
                    winreg.DeleteValue(k, APP)
                except OSError:
                    pass
        return
    f = _autostart_file()
    if not on:
        f.unlink(missing_ok=True)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    args = [sys.executable, "--background"] if FROZEN else [sys.executable, str(Path(__file__).resolve()), "--background"]
    if sys.platform == "darwin":
        items = "".join(f"<string>{a}</string>" for a in args)
        f.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict><key>Label</key>'
                     f'<string>org.kunyu.paperscroll</string><key>ProgramArguments</key><array>{items}</array>'
                     '<key>RunAtLoad</key><true/></dict></plist>\n', encoding="utf-8")
    else:
        f.write_text("[Desktop Entry]\nType=Application\nName=PaperScroll\nExec=" + " ".join(f'"{a}"' for a in args)
                     + "\nX-GNOME-Autostart-enabled=true\n", encoding="utf-8")


# ------------------------------------------------------------------ updates

def _as_tuple(v: str) -> tuple:
    return tuple(int(x) for x in v.split(".")[:3] if x.isdigit())


def latest_release() -> dict | None:
    """The latest GitHub release: {'tag', 'newer', 'installer': {'name', 'url', 'size'} | None, 'sums'}.
    None when GitHub cannot be reached (failures are not errors: the app works offline)."""
    try:
        req = urllib.request.Request("https://api.github.com/repos/yanggoumao2/paperscroll/releases/latest",
                                     headers={"User-Agent": "PaperScroll-desktop", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            rel = json.loads(r.read())
    except Exception:
        return None
    tag = (rel.get("tag_name") or "").lstrip("v")
    assets = rel.get("assets") or []
    setup = next((a for a in assets if a.get("name", "").startswith("PaperScroll-Setup-") and a["name"].endswith(".exe")), None)
    sums = next((a for a in assets if a.get("name") == "SHA256SUMS.txt"), None)
    return {"tag": tag, "newer": bool(tag) and _as_tuple(tag) > _as_tuple(__version__),
            "installer": {"name": setup["name"], "url": setup["browser_download_url"], "size": setup.get("size")} if setup else None,
            "sums": sums["browser_download_url"] if sums else None}


def newer_release() -> str | None:
    rel = latest_release()
    return rel["tag"] if rel and rel["newer"] else None


UPDATE = {"state": "idle", "progress": 0.0, "error": None}


def install_update(on_started=None) -> str | None:
    """Download the newest installer, check its size and SHA-256, start it silently (it closes this app, installs
    over it and opens it again) and call on_started(). Returns an error message, or None when the installer runs.
    The library in the data folder is not touched by the installer, so nothing is rebuilt."""
    import hashlib
    import tempfile
    if sys.platform != "win32" or not FROZEN:
        return "自动更新只支持 Windows 安装版，请到 GitHub 下载新版"
    UPDATE.update(state="checking", progress=0.0, error=None)
    rel = latest_release()
    if not rel:
        UPDATE.update(state="error", error="连不上 GitHub"); return UPDATE["error"]
    if not rel["newer"]:
        UPDATE.update(state="idle"); return "已经是最新版本"
    a = rel["installer"]
    if not a:
        UPDATE.update(state="error", error="新版本没有 Windows 安装包"); return UPDATE["error"]
    dest = Path(tempfile.gettempdir()) / a["name"]
    try:
        UPDATE["state"] = "downloading"
        h = hashlib.sha256()
        req = urllib.request.Request(a["url"], headers={"User-Agent": "PaperScroll-desktop"})
        with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
            total, got = a.get("size") or int(r.headers.get("Content-Length") or 0), 0
            while chunk := r.read(1 << 16):
                f.write(chunk); h.update(chunk); got += len(chunk)
                if total:
                    UPDATE["progress"] = got / total
        if a.get("size") and got != a["size"]:
            raise RuntimeError(f"下载不完整（{got} / {a['size']} 字节）")
        if rel["sums"]:
            req = urllib.request.Request(rel["sums"], headers={"User-Agent": "PaperScroll-desktop"})
            with urllib.request.urlopen(req, timeout=20) as r:
                want = {ln.split()[-1]: ln.split()[0] for ln in r.read().decode().splitlines() if len(ln.split()) == 2}
            if a["name"] in want and want[a["name"]].lower() != h.hexdigest():
                raise RuntimeError("安装包校验失败（SHA-256 不一致），已放弃")
        UPDATE["state"] = "installing"
        flags = 0x00000008 | 0x00000200 | 0x08000000   # DETACHED_PROCESS | NEW_PROCESS_GROUP | NO_WINDOW
        subprocess.Popen([str(dest), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/UPDATE=1"],
                         creationflags=flags, close_fds=True)
        log.info("update %s -> %s: installer started", __version__, rel["tag"])
    except Exception as ex:
        log.exception("update failed")
        UPDATE.update(state="error", error=str(ex) or repr(ex))
        return UPDATE["error"]
    if on_started:
        on_started()
    return None


# ------------------------------------------------------------------ tray

def _icon_image():
    from PIL import Image
    for p in (BASE / "desktop" / "icon.png", BASE / "web" / "icon-192.png"):
        if p.exists():
            return Image.open(p)
    return Image.new("RGB", (64, 64), (194, 59, 34))


def make_tray(show, quit_, update_started=None):
    """show(frag) opens the window (frag '#connect' for pairing); quit_() ends the app."""
    import pystray
    from pystray import Menu, MenuItem as Item
    update = {"tag": None}

    def sync(_icon=None, _item=None):
        from paperscroll import jobs
        jobs.trigger()
        icon.notify("开始同步论文", APP)

    def toggle_autostart(_icon, _item):
        set_autostart(not autostart_enabled())

    def open_data(_icon=None, _item=None):
        if sys.platform == "win32":
            os.startfile(config.DATA)   # noqa: S606
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(config.DATA)])

    menu = Menu(
        Item("打开 PaperScroll", lambda: show(""), default=True),
        Item("连接手机…", lambda: show("#connect")),
        Item("立即同步论文", sync),
        Menu.SEPARATOR,
        Item("开机时自动启动", toggle_autostart, checked=lambda _i: autostart_enabled()),
        Item("打开数据文件夹", open_data),
        Item(lambda _i: f"更新到 {update['tag']}（论文库保留）" if update["tag"] else f"版本 {__version__}",
             lambda: run_update(), enabled=lambda _i: bool(update["tag"])),
        Menu.SEPARATOR,
        Item("退出", lambda: quit_()),
    )
    def run_update():
        def work():
            icon.notify("正在下载新版本，装好后会自动重新打开", APP)
            err = install_update(update_started)
            if err:
                icon.notify(f"更新没有完成：{err}", APP)
                webbrowser.open(RELEASES)
        threading.Thread(target=work, daemon=True).start()

    # the X11 tray backend (Linux) can only show Latin-1 text in the title
    icon = pystray.Icon(APP, _icon_image(), APP if sys.platform.startswith("linux") else f"{APP} · 运行中", menu)

    def later():
        update["tag"] = newer_release()
        if update["tag"]:
            icon.update_menu()
            icon.notify(f"PaperScroll {update['tag']} 已发布：托盘菜单或「设置 → 关于」里一键更新", APP)
    threading.Thread(target=later, daemon=True).start()
    return icon


# ------------------------------------------------------------------ main

def main() -> None:
    background = "--background" in sys.argv
    cfg = first_run_config()
    port = int(cfg.get("port", 8765))
    if ping(port):   # already running: this launch only brings up its window
        if not background and not ask_running_to_show(port):
            open_in_browser(port)
        return
    port = pick_port(cfg)
    native = webview_available()
    log.info("PaperScroll desktop %s starting on %s:%s, data %s, window: %s", __version__, cfg["host"], port,
             config.DATA, "webview" if native else "browser")

    from paperscroll.main import app
    window = NativeWindow(port, background) if native else None
    show = window.show if window else (lambda frag="": open_in_browser(port, frag))
    add_show_route(app, show)

    server, thread = start_server(cfg, port)
    if not server.started:
        log.error("server did not start")
        return

    if window:
        icon = None

        def quit_():
            if window.quitting:
                return
            window.quitting = True
            log.info("Desktop quit requested; stopping HTTP service")
            server.should_exit = True
            if sys.platform == "darwin":
                from AppKit import NSApp, NSEvent, NSApplicationDefined, NSMakePoint
                from PyObjCTools import AppHelper

                # The tray and webview share NSApplication. Stop its loop on the main thread.
                def stop_application():
                    app = NSApp()
                    app.stop_(None)
                    # Wake the loop so AppKit can observe the stop request.
                    event = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                        NSApplicationDefined, NSMakePoint(0, 0), 0, 0.0, 0, None, 0, 0, 0
                    )
                    app.postEvent_atStart_(event, True)

                AppHelper.callAfter(stop_application)
            else:
                if icon:
                    icon.stop()
                window.quit()

        def terminate_():   # macOS asks the app to quit (⌘Q, Dock, log out): stop serving before the process ends
            window.quitting = True
            log.info("macOS quit requested; stopping HTTP service")
            server.should_exit = True
            thread.join(timeout=5)
        window.api._on_update_started = lambda: threading.Timer(1.5, quit_).start()
        try:   # no tray on some Linux desktops (or an X11 tray that fails): closing the window then quits
            icon = make_tray(show, quit_, update_started=lambda: threading.Timer(0.5, quit_).start())
            where = {"darwin": "点 Dock 或菜单栏图标重新打开，⌘Q 退出", "win32": "从右下角托盘图标打开或退出"}
            window.on_hide = lambda: icon.notify("PaperScroll 还在后台运行，手机可以继续连接。"
                                                 + where.get(sys.platform, "从托盘图标打开或退出") + "。", APP)
            icon.run_detached()
        except Exception:
            log.exception("tray unavailable")
            window.has_tray = False
            icon = None
        window.run(terminate_)
        try:
            if icon:
                icon.stop()
        except Exception:
            pass
    else:
        if not background:
            open_in_browser(port)

        def quit_():
            server.should_exit = True
            icon.stop()
        try:
            icon = make_tray(show, quit_, update_started=lambda: threading.Timer(0.5, quit_).start())
            icon.run()
        except Exception:   # no tray available (some Linux desktops): keep serving until killed
            log.exception("tray unavailable")
            thread.join()
    server.should_exit = True
    thread.join(timeout=10)


if __name__ == "__main__":
    main()
