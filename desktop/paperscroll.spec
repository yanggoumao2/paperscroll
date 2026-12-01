# PyInstaller build of the PaperScroll desktop app (one folder, no console, own window via pywebview). Used by build-windows.ps1 / build.sh.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

HERE = Path(SPECPATH)
ROOT = HERE.parent

datas = [
    (str(ROOT / "web"), "web"),                                   # the interface (and web/download/PaperScroll.apk if built)
    (str(ROOT / "server" / "paperscroll" / "venue_tiers.json"), "paperscroll"),
    (str(ROOT / "server" / "paperscroll" / "journals.json"), "paperscroll"),   # the journal list (sources.py)
    (str(ROOT / "server" / "paperscroll" / "subfields.json"), "paperscroll"),  # OpenAlex fields (venue suggestions)
    (str(HERE / "icon.png"), "desktop"),
]
datas += collect_data_files("fastembed")
hidden = (collect_submodules("paperscroll") + collect_submodules("uvicorn") + collect_submodules("zeroconf")
          + ["pystray._win32" if sys.platform == "win32" else "pystray._darwin" if sys.platform == "darwin"
             else "pystray._xorg"])
# the app window (pywebview; pyinstaller-hooks-contrib collects its WebView2 / pythonnet files)
_engines = {"win32": ("winforms", "edgechromium", "mshtml"), "darwin": ("cocoa",)}.get(sys.platform, ("qt",))
hidden += collect_submodules("webview", filter=lambda n: not n.startswith("webview.platforms.")
                             or n.split(".")[2] in _engines) + (["clr"] if sys.platform == "win32" else [])

a = Analysis(
    [str(HERE / "paperscroll_desktop.py")],
    pathex=[str(ROOT / "server")],
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "PyQt5", "PySide6"],
    # LGPL packages stay as plain .py files next to the exe, so users can replace them
    module_collection_mode={"zeroconf": "py", "pystray": "py"},
    noarchive=False,
)
if sys.platform == "win32":
    # Some wheel ships an old VC++ runtime (14.27) that PyInstaller picks up; ONNX Runtime >= 1.2x then crashes
    # with an access violation while loading. Bundle the build machine's current runtime instead.
    import os
    sys32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    crt = {"msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "vcruntime140.dll", "vcruntime140_1.dll"}
    a.binaries = [b for b in a.binaries if Path(b[0]).name.lower() not in crt]
    a.binaries += [(n, str(sys32 / n), "BINARY") for n in sorted(crt) if (sys32 / n).exists()]

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="PaperScroll",
    icon=str(HERE / "icon.ico"),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="PaperScroll", upx=False)

if sys.platform == "darwin":
    import re as _re
    _ver = _re.search(r'__version__ = "(.+?)"', (ROOT / "server" / "paperscroll" / "__init__.py").read_text()).group(1)
    app = BUNDLE(coll, name="PaperScroll.app", icon=str(HERE / "icon.png"), bundle_identifier="org.kunyu.paperscroll",
                 info_plist={"CFBundleShortVersionString": _ver, "CFBundleName": "PaperScroll",
                             "NSHighResolutionCapable": True, "NSLocalNetworkUsageDescription":
                             "PaperScroll lets your phone on the same Wi-Fi read your library."})
