"""Disk use of the library and its caches, and the housekeeping that keeps it bounded.

The library itself is bounded by the sync window (jobs.py deletes papers older than it). The caches grow with use, so
each has a limit: card figures and full texts not looked at for 30 days are removed, and each is capped in size
(least recently used first). Papers the reader liked, saved or wrote a note on keep everything."""
from __future__ import annotations

import logging
import shutil
import time
from pathlib import Path

from . import config, db

log = logging.getLogger("paperscroll.storage")

AI_KEEP_DAYS = 30          # a paper's AI conversation folder (its paper.md) after the last question
WEBVIEW_CACHE = 30_000_000  # the desktop window's own HTTP cache (desktop/paperscroll_desktop.py passes it on)


def _size(p: Path) -> int:
    try:
        if not p.exists():
            return 0
        if p.is_file():
            return p.stat().st_size
        total = 0
        for f in p.rglob("*"):
            try:
                if f.is_file():
                    total += f.stat().st_size
            except OSError:
                pass
        return total
    except OSError:
        return 0


def kept_ids() -> set[str]:
    """Papers whose caches are never removed: liked, saved or noted."""
    con = db.connect()
    try:
        return {r["id"] for r in con.execute("SELECT id FROM interactions WHERE liked=1 OR saved=1 OR comment IS NOT NULL")}
    finally:
        con.close()


def usage() -> dict:
    from . import figures, fulltext
    d = config.DATA
    window = int(config.load().get("window_days", 90))
    lib = sum(_size(Path(str(config.DB_PATH) + s)) for s in ("", "-wal", "-shm"))
    parts = [
        {"key": "library", "label": "论文库", "bytes": lib, "note": f"预印本保留 {window} 天，期刊与会议保留 {max(window, 365)} 天"},
        {"key": "model", "label": "检索模型", "bytes": _size(config.MODEL_DIR) + _size(d / "hf"), "note": "固定大小"},
        {"key": "figs", "label": "卡片配图", "bytes": _size(config.FIG_DIR), "limit": figures.FIG_MAX,
         "note": f"{figures.FIG_KEEP_DAYS} 天没看过的自动删除"},
        {"key": "fulltext", "label": "全文缓存", "bytes": _size(fulltext._dir()), "limit": fulltext.CACHE_MAX,
         "note": f"{fulltext.KEEP_DAYS} 天没打开的自动删除"},
        {"key": "ai", "label": "AI 对话", "bytes": _size(d / "ai"), "note": f"{AI_KEEP_DAYS} 天没再问的自动删除"},
        {"key": "webview", "label": "窗口缓存", "bytes": _size(d / "webview"), "limit": WEBVIEW_CACHE},
    ]
    parts = [p for p in parts if p["bytes"] or p["key"] in ("library", "figs")]
    return {"total": sum(p["bytes"] for p in parts), "parts": parts}


def prune_ai(keep_days: int = AI_KEEP_DAYS) -> int:
    root = config.DATA / "ai"
    if not root.exists():
        return 0
    now, n = time.time(), 0
    for f in root.iterdir():
        try:
            if f.is_dir() and now - f.stat().st_mtime > keep_days * 86400:
                shutil.rmtree(f, ignore_errors=True)
                n += 1
        except OSError:
            pass
    return n


def housekeeping(everything: bool = False) -> dict:
    """Apply the limits (after each sync, and once at start-up). everything: the 清理缓存 button: every cache
    except those of liked, saved or noted papers."""
    from . import figures, fulltext
    out = {}
    for name, fn in (("figs", lambda: figures.prune(0, 0) if everything else figures.prune()),
                     ("fulltext", lambda: fulltext.prune(0, 0) if everything else fulltext.prune()),
                     ("ai", lambda: prune_ai(0 if everything else AI_KEEP_DAYS))):
        try:
            out[name] = fn()
        except Exception:
            log.exception("housekeeping %s failed", name)
    try:   # saved AI answers of papers that left the library (and are not kept)
        with db.writer() as w:
            w.execute("DELETE FROM ai_cache WHERE pid NOT IN (SELECT id FROM papers) AND pid NOT IN "
                      "(SELECT id FROM interactions WHERE liked=1 OR saved=1 OR comment IS NOT NULL)")
    except Exception:
        log.exception("housekeeping ai_cache failed")
    return out
