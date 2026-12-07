"""HTTP API + static web UI."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import mimetypes
import re
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__, auth, config, db, figures, jobs, rank
from .embed import INDEX

mimetypes.add_type("text/javascript", ".mjs")   # pdf.js modules; Windows' registry may not know the extension

log = logging.getLogger("paperscroll")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    auth.token()   # created on first start
    jobs.start()
    from . import storage   # caches over their limits (older versions had none): trim them once, in the background
    threading.Thread(target=storage.housekeeping, daemon=True, name="housekeeping").start()
    cfg = config.load()
    if cfg.get("host") in ("0.0.0.0", "::"):
        from . import discovery
        threading.Thread(target=discovery.start, args=(int(cfg.get("port", 8765)),), daemon=True).start()
    if cfg.get("auto_tailscale"):
        from . import connect
        threading.Thread(target=connect.auto_tailscale, daemon=True).start()
    yield
    jobs.stop()
    from . import discovery
    discovery.stop()


app = FastAPI(title="PaperScroll", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# ------------------------------------------------------------------ status / config

_WV = {"at": 0.0, "v": "0"}


def web_version() -> str:
    """Changes whenever any UI file changes; the app compares it to offer a reload. (Walking the folder on every
    page load is slow on Windows, so the answer is reused for a few seconds.)"""
    now = time.time()
    if now - _WV["at"] > 5:
        m = max((p.stat().st_mtime for p in config.WEB.rglob("*") if p.is_file() and "download" not in p.parts), default=0)
        _WV.update(at=now, v=str(int(m)))
    return _WV["v"]


# The page names its scripts and stylesheets with ?v=<UI version>: the phone keeps them for good and asks again
# only after an update. Before, every start re-asked the computer about every file (one round trip each, slow
# over a Tailscale relay).
_ASSET = re.compile(r'((?:src|href)=")((?!https?:|/|data:|#)[^"?]+\.(?:js|css))"')
_INDEX = {"v": None, "html": ""}


def _index_html() -> str:
    v = web_version()
    if _INDEX["v"] != v:
        html = (config.WEB / "index.html").read_text("utf-8")
        html = _ASSET.sub(lambda m: f'{m.group(1)}{m.group(2)}?v={v}"', html).replace("__PS_V__", v)
        _INDEX.update(v=v, html=html)
    return _INDEX["html"]


class _TextGZip:
    """gzip for text (pages, scripts, styles, JSON): about a quarter of the bytes. Pictures, fonts, PDFs and the
    APK are already compressed and pass through untouched."""
    SKIP = ("/api/img/", "/api/ft/img/", "/api/ft/pdf/", "/fonts/", "/download/")

    def __init__(self, app):
        from starlette.middleware.gzip import GZipMiddleware
        self.app, self.gz = app, GZipMiddleware(app, minimum_size=1024, compresslevel=6)

    async def __call__(self, scope, receive, send):
        p = scope.get("path", "") if scope["type"] == "http" else ""
        if scope["type"] == "http" and not p.startswith(self.SKIP) and not p.endswith((".png", ".jpg", ".webp", ".woff2", ".pdf", ".apk", ".ico")):
            return await self.gz(scope, receive, send)
        return await self.app(scope, receive, send)


app.add_middleware(_TextGZip)


@app.middleware("http")
async def no_stale_ui(request, call_next):
    resp = await call_next(request)
    path = request.url.path
    if request.query_params.get("v") and path.endswith((".js", ".css", ".mjs")) and resp.status_code == 200:
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"   # versioned by the page
    elif path.startswith("/fonts/"):
        resp.headers["Cache-Control"] = "public, max-age=2592000"
    elif not path.startswith("/api/") and not path.startswith("/download/") and not path.startswith("/vendor/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.middleware("http")
async def access(request, call_next):
    """Every request needs the pairing token (see auth.py), except pairing itself and a few public files."""
    path = request.url.path
    if not auth.enabled() or request.method == "OPTIONS" or auth.public(path):
        return await call_next(request)
    t = auth.from_request(request)
    if not auth.valid(t):
        if path.startswith("/api/"):
            return JSONResponse({"detail": "这台设备还没有和电脑配对", "unpaired": True}, status_code=401)
        return FileResponse(config.WEB / "locked.html", headers={"Cache-Control": "no-store"})
    if request.query_params.get("t") and request.method == "GET" and not path.startswith("/api/"):
        # opened from a pairing link: keep the token in a cookie and take it out of the address bar
        q = [(k, v) for k, v in request.query_params.multi_items() if k != "t"]
        resp = RedirectResponse(path + ("?" + urlencode(q) if q else ""), status_code=303)
    else:
        resp = await call_next(request)
    if request.cookies.get(auth.COOKIE) != t:
        resp.set_cookie(auth.COOKIE, t, max_age=10 * 365 * 86400, httponly=True, samesite="lax")
    return resp


# ------------------------------------------------------------------ pairing

@app.get("/api/ping")
def ping(request: Request):
    """Public: lets the phone app check that an address is a PaperScroll server, and whether it is paired."""
    from .connect import computer_name
    return {"app": "paperscroll", "name": computer_name(), "version": __version__,
            "paired": auth.valid(auth.from_request(request))}


class PairIn(BaseModel):
    code: str


@app.post("/api/pair")
def pair(p: PairIn):
    """Trade the 6-digit code shown on the computer for the access token."""
    if not auth.redeem(p.code):
        raise HTTPException(403, "配对码不对或已过期：看电脑上「手机连接」里显示的最新配对码")
    from . import connect
    c = connect.addresses()
    return {"token": auth.token(), "targets": c["targets"], "name": c["name"]}


@app.get("/api/session")
def session():
    """For a paired browser: the token, so an iPhone can keep it in the address it adds to the Home Screen."""
    return {"token": auth.token()}


@app.post("/api/connect/reset")
def connect_reset():
    """Unpair every device. This browser gets the new token straight away."""
    t = auth.reset_token()
    resp = JSONResponse({"ok": True})
    resp.set_cookie(auth.COOKIE, t, max_age=10 * 365 * 86400, httponly=True, samesite="lax")
    return resp


@app.get("/pair")
def pair_page():
    return FileResponse(config.WEB / "pair.html", headers={"Cache-Control": "no-store"})


@app.get("/manifest.webmanifest")
def manifest(request: Request):
    """Home-screen apps on iPhone keep their own cookies, so a paired device's start address carries the token."""
    m = json.loads((config.WEB / "manifest.webmanifest").read_text(encoding="utf-8"))
    t = auth.from_request(request)
    if auth.valid(t):
        m["start_url"] = "/?t=" + t
    return JSONResponse(m, media_type="application/manifest+json", headers={"Cache-Control": "no-store"})


@app.get("/api/status")
def status():
    con = db.connect()
    total = con.execute("SELECT COUNT(*) c FROM papers").fetchone()["c"]
    newest = con.execute("SELECT MAX(published) m FROM papers").fetchone()["m"]
    enriched = con.execute("SELECT COUNT(*) c FROM papers WHERE s2_at IS NOT NULL").fetchone()["c"]
    oa = con.execute("SELECT COUNT(*) c FROM papers WHERE oa_at IS NOT NULL").fetchone()["c"]
    con.close()
    cfg = config.load()
    return {"papers": total, "indexed": len(INDEX.ids), "s2_enriched": enriched, "newest": newest,
            "job": jobs.STATUS, "categories": cfg["categories"], "window_days": cfg["window_days"],
            "sync_times": cfg["sync_times"], "has_s2_key": bool(cfg.get("s2_api_key")),
            "has_openalex_key": bool(cfg.get("openalex_api_key")), "has_deepl_key": bool(cfg.get("deepl_api_key")),
            # only the last 4 characters, so you can see which key is saved (every request here is from a paired device)
            "keys": {k: _tail(cfg.get(f"{k}_api_key")) for k in ("openalex", "s2", "deepl", "deepseek")},
            "openalex_usage": _oa_usage(),
            "translate_lang": cfg.get("translate_lang", "ZH-HANS"), "oa_enriched": oa, "web_version": web_version(),
            "venue_names": _venue_names(cfg["categories"])}


def _venue_names(cats: list[str]) -> dict:
    """journal.<id> -> {name, type} for the followed journals and conferences (names for the settings chips)."""
    from . import sources
    v = sources.venues()
    out = {}
    for c in cats:
        head, _, sid = c.partition(".")
        if head == "journal" and sid in v:
            out[c] = {"name": v[sid]["name"], "type": v[sid].get("type") or "journal"}
    return out


class ConfigIn(BaseModel):
    categories: list[str] | None = None
    window_days: int | None = None
    s2_api_key: str | None = None
    openalex_api_key: str | None = None
    deepl_api_key: str | None = None
    deepseek_api_key: str | None = None
    translate_lang: str | None = None
    translate_engine: str | None = None   # auto / deepl / ai (translate.ENGINES)
    venues: dict[str, dict] | None = None   # journals / conferences added by search: OpenAlex id -> {name, type}


CAT_RE = re.compile(r"^[a-z\-]+(\.[A-Za-z0-9\-]+)?$")   # arXiv codes, biorxiv.neuroscience, journal.S137773608


def _tail(v: str | None) -> str | None:
    v = (v or "").strip()
    return ("••••" + v[-4:]) if len(v) >= 8 else ("••••" if v else None)


def _oa_usage() -> dict:
    from . import openalex
    return openalex.usage()


class KeyCheckIn(BaseModel):
    key: str | None = None


@app.post("/api/openalex/check")
def openalex_check(k: KeyCheckIn):
    from . import openalex
    return openalex.check_key(k.key)


@app.put("/api/config")
def put_config(c: ConfigIn):
    cfg = config.load()
    before = (list(cfg.get("categories") or []), cfg.get("window_days"))
    if c.categories is not None:
        cats = [x.strip() for x in c.categories if x.strip()]
        bad = [x for x in cats if not CAT_RE.match(x)]
        if bad or not cats:
            raise HTTPException(400, f"invalid categories: {bad}")
        cfg["categories"] = list(dict.fromkeys(cats))
    if c.venues is not None or c.categories is not None:
        from . import sources
        known = dict(cfg.get("venues") or {})
        for sid, v in (c.venues or {}).items():
            if sources.SOURCE_ID.match(sid) and isinstance(v, dict) and isinstance(v.get("name"), str) and v["name"].strip():
                known[sid] = {"name": v["name"].strip()[:200],
                              "type": "conference" if v.get("type") == "conference" else "journal"}
        # keep only venues still followed
        cfg["venues"] = {k: v for k, v in known.items() if f"journal.{k}" in cfg["categories"]}
    if c.window_days is not None:
        cfg["window_days"] = max(7, min(730, c.window_days))
    if c.s2_api_key is not None:
        cfg["s2_api_key"] = c.s2_api_key.strip()
    if c.openalex_api_key is not None:
        cfg["openalex_api_key"] = c.openalex_api_key.strip()
    if c.deepl_api_key is not None:
        cfg["deepl_api_key"] = c.deepl_api_key.strip()
    if c.deepseek_api_key is not None:
        k = c.deepseek_api_key.strip()
        if len(k) > 200 or not k.isascii() or not k.isprintable():   # it goes into an HTTP header
            raise HTTPException(400, "DeepSeek API key 格式不对")
        cfg["deepseek_api_key"] = k
    if c.translate_lang is not None:
        from .translate import LANGS
        if c.translate_lang not in LANGS:
            raise HTTPException(400, "unsupported language")
        cfg["translate_lang"] = c.translate_lang
    if c.translate_engine is not None:
        from .translate import ENGINES
        if c.translate_engine not in ENGINES:
            raise HTTPException(400, "unsupported translation engine")
        cfg["translate_engine"] = c.translate_engine
    config.save(cfg)
    if c.deepseek_api_key is not None:   # the AI tool list must see the new key at once
        from . import agents
        agents._cache["at"] = 0.0
    if (cfg["categories"], cfg["window_days"]) != before:   # settings save as they change: sync only when needed
        jobs.trigger()
    return status()


@app.post("/api/sync")
def sync():
    return {"started": jobs.trigger()}


# ------------------------------------------------------------------ profile + feed

class ProfileIn(BaseModel):
    topic: str = ""
    keywords: str = ""
    prefs: dict = {}


@app.get("/api/profile")
def get_profile():
    return rank.get_profile()


@app.put("/api/profile")
def put_profile(p: ProfileIn):
    out = rank.set_profile(p.topic, p.keywords, p.prefs)
    if p.topic.strip() and not db.kv_get("synced_cats"):   # first-run setup finished: start the first sync
        jobs.trigger()
    return out


class FeedIn(BaseModel):
    n: int = 6
    pin: str | None = None


_bg: set = set()   # background tasks kept alive until done


async def _warm_after(task, ids):
    try:
        await task
    except Exception:
        pass
    await figures.warm(ids)


@app.post("/api/feed")
async def feed(f: FeedIn):
    cfg = config.load()
    if not INDEX.ready.is_set():   # just started: the library is still loading in the background
        await asyncio.to_thread(INDEX.ready.wait, 90)
    ids, exp, why = rank.feed(max(1, min(20, f.n)), int(cfg["window_days"]), f.pin, cfg.get("recommender", "v2"))
    task = asyncio.ensure_future(figures.ensure(ids))
    # then make the pictures themselves right away, in the background: by the time the phone asks, they are on disk
    _bg.add(w := asyncio.ensure_future(_warm_after(task, ids)))
    w.add_done_callback(_bg.discard)
    try:   # wait briefly for figures/affiliations; the rest is fetched lazily by /api/img
        await asyncio.wait_for(asyncio.shield(task), 1.5)   # the card shows the picture whenever it arrives
    except asyncio.TimeoutError:
        pass
    cards = rank.cards_for(ids)
    for c in cards:
        c["explore"] = c["id"] in exp
        c["why"] = why.get(c["id"], {})
    out = {"cards": cards, "indexed": len(INDEX.ids), "job": jobs.STATUS}
    if not cards:   # why it is empty: papers from the followed sources not embedded yet, or truly read through
        out["pending"] = await asyncio.to_thread(rank.pending_followed)
    return out


@app.get("/api/recsys")
def recsys_state():
    """What the recommender has learned so far: interests, usual dwell time."""
    from . import recsys
    return {**recsys.explain(), "version": config.load().get("recommender", "v2")}


@app.get("/api/trends")
async def trends_view():
    """领域风向: the last computed directions of your field, progress, and the fields to choose from."""
    from . import trends
    return await asyncio.to_thread(trends.view)


class TrendsIn(BaseModel):
    scope: str | None = None   # an arXiv category you follow; empty = the one most of your reading comes from


@app.post("/api/trends/refresh")
def trends_refresh(t: TrendsIn):
    from . import trends
    scope = (t.scope or "").strip() or None
    trends.set_scope(scope)
    started = trends.refresh(scope)
    return {"started": started, "status": dict(trends.STATE)}


class TranslateIn(BaseModel):
    id: str | None = None             # translate this paper's title + abstract sentences
    texts: list[str] | None = None    # or arbitrary selected text
    lang: str | None = None
    xml: bool = False                 # texts are full-text paragraphs: English, <x i="n"/> marks formulas/citations to keep


@app.post("/api/translate")
def translate_(t: TranslateIn):
    """Translate on demand only (a tap on 译, or a text selection); results are cached per language."""
    from . import translate as tr
    lang = t.lang or config.load().get("translate_lang", tr.DEFAULT_LANG)
    try:
        if t.id:
            c = rank.cards_for([t.id])
            if not c:
                raise HTTPException(404, "unknown paper")
            c = c[0]
            sents = c["sents"] or [c["abstract"]]
            out = tr.translate([c["title"]] + sents, lang)
            return {"lang": lang, "title": out[0], "sents": out[1:]}
        if t.xml:
            texts = [x[:12000] for x in (t.texts or [])][:50]
            if not texts:
                raise HTTPException(400, "nothing to translate")
            return {"lang": lang, "texts": tr.translate(texts, lang, source="EN", xml=True)}
        texts = [x[:5000] for x in (t.texts or [])][:20]
        if not texts:
            raise HTTPException(400, "nothing to translate")
        return {"lang": lang, "texts": tr.translate(texts, lang, source=None)}
    except tr.TranslateError as e:
        raise HTTPException(400, str(e))


@app.get("/api/translate/info")
def translate_info():
    from . import translate as tr
    cfg = config.load()
    eng = tr.engine(cfg)
    return {"langs": tr.LANGS, "lang": cfg.get("translate_lang", tr.DEFAULT_LANG),
            "engine": cfg.get("translate_engine") or "auto", "active": eng, "ai_enabled": bool(cfg.get("ai_enabled")),
            "has_key": bool(cfg.get("deepl_api_key")), "usage": tr.usage() if eng == "deepl" else None}


# ------------------------------------------------------------------ AI tools installed on this computer (agents.py)

@app.get("/api/agents")
def agents_list(refresh: bool = False):
    """Detection, models and quota left. Reads local files and runs --version / login checks only: no model call."""
    from . import agents
    cfg = config.load()
    ps = [dict(p) for p in agents.detect(force=refresh)]
    for p in ps:
        if p["usable"]:
            p["model_list"] = agents.models_for(p["id"])
            p["model"] = agents.model_for(p["id"])
            p["usage"] = agents.usage(p["id"])
    return {"providers": ps, "enabled": bool(cfg.get("ai_enabled")), "default": cfg.get("agent_provider", "")}


class AgentSettingsIn(BaseModel):
    enabled: bool | None = None
    provider: str | None = None
    models: dict[str, str] | None = None


@app.put("/api/agents/settings")
def agents_settings(s: AgentSettingsIn):
    from . import agents
    cfg = config.load()
    if s.provider is not None:
        if s.provider and s.provider not in agents.BY_ID:
            raise HTTPException(400, "unknown AI tool")
        cfg["agent_provider"] = s.provider
    if s.models is not None:
        ms = dict(cfg.get("agent_models") or {})
        for pid, m in s.models.items():
            if pid not in agents.BY_ID or (m and not agents.MODEL_RE.match(m)):
                raise HTTPException(400, "bad model")
            ms[pid] = m
        cfg["agent_models"] = ms
    if s.enabled is not None:
        if s.enabled and not any(p["usable"] for p in agents.detect()):
            raise HTTPException(400, "这台电脑上没有可用的 AI 工具，不能开启")
        cfg["ai_enabled"] = s.enabled
    config.save(cfg)
    return agents_list()


class AgentTestIn(BaseModel):
    provider: str


@app.post("/api/agents/test")
def agents_test(t: AgentTestIn):
    from . import agents
    if t.provider not in agents.BY_ID:
        raise HTTPException(400, "unknown AI tool")
    if not config.load().get("ai_enabled"):
        raise HTTPException(400, "先打开「使用 AI 工具」开关；关闭时不会调用任何模型")
    return {"job": agents.submit("test", agents.self_test, t.provider)}


@app.get("/api/ai/state")
def ai_state():
    from . import ai
    return ai.state()


class ExplainIn(BaseModel):
    id: str
    kind: str                         # "sent": whole sentences of one paragraph; "eq": a display formula
    anchor: str                       # the paragraph's or formula's key in the reader (ai.paragraph_keys)
    range: list[int] | None = None    # sentences [first, last] within the paragraph
    text: str                         # those sentences (formulas as $tex$), or the formula's TeX
    tag: str | None = None            # the formula's number, "(3)"
    question: str | None = None       # a follow-up question about the same unit
    regen: bool = False


@app.get("/api/venues/fields")
def venues_fields():
    """OpenAlex's fields and subfields (Chinese and English names), to pick research areas in the settings."""
    from . import sources
    return {"fields": sources.SUBFIELDS}


@app.get("/api/venues/suggest")
def venues_suggest(subfield: int):
    """The leading journals and conferences of one subfield, best first (sources.suggest_venues)."""
    from . import sources
    try:
        return {"items": sources.suggest_venues(subfield)}
    except ValueError:
        raise HTTPException(400, "unknown subfield")
    except httpx.HTTPError as e:
        raise HTTPException(502, f"OpenAlex 暂时连不上：{e.__class__.__name__}")


@app.get("/api/venues/search")
def venues_search(q: str = ""):
    """Any journal or conference in OpenAlex, to follow it (one OpenAlex request)."""
    from . import sources
    try:
        return {"items": sources.search_venues(q)}
    except httpx.HTTPError as e:
        raise HTTPException(502, f"OpenAlex 暂时连不上：{e.__class__.__name__}")


@app.get("/api/storage")
def storage_usage():
    from . import storage
    return storage.usage()


@app.post("/api/storage/clean")
async def storage_clean():
    """清理缓存: figures, full texts and AI conversations, except those of liked, saved or noted papers."""
    from . import storage
    out = await asyncio.to_thread(storage.housekeeping, True)
    return {"done": out, **storage.usage()}


@app.get("/api/ai/history/{pid:path}")
def ai_history(pid: str):
    from . import ai
    return {"items": ai.history(pid)}


@app.post("/api/ai/explain")
async def ai_explain(e: ExplainIn):
    from . import agents, ai
    try:
        return await ai.explain(e.id, e.model_dump(exclude={"id", "regen"}), regen=e.regen)
    except agents.AgentError as ex:
        raise HTTPException(400, str(ex))


@app.get("/api/agents/job/{jid}")
def agents_job(jid: str):
    from . import agents
    j = agents.JOBS.get(jid)
    if not j:
        raise HTTPException(404, "unknown job")
    return j


@app.get("/api/connect")
def connect_info():
    """Addresses a phone can use to reach this computer (Tailscale / LAN), for the 手机连接 section."""
    from . import connect
    return connect.addresses()


@app.post("/api/recsys/reset")
def recsys_reset():
    """Forget what the recommender learned from your reading (events and "not interested" marks). Likes, saves,
    notes and your topic stay; they are yours to change in 书房 / 设置."""
    with db.writer() as w:
        n = w.execute("DELETE FROM events").rowcount
        h = w.execute("UPDATE interactions SET hidden=0 WHERE hidden=1").rowcount
    return {"ok": True, "events": n, "unhidden": h}


@app.post("/api/reset_seen")
def reset_seen():
    with db.writer() as w:
        w.execute("DELETE FROM seen")
    return {"ok": True}


@app.get("/api/paper/{pid:path}")
async def paper(pid: str):
    await figures.ensure([pid])
    cards = rank.cards_for([pid])
    if not cards:
        raise HTTPException(404, "paper not in local database")
    return cards[0]


@app.get("/api/fulltext/{pid:path}")
async def fulltext_doc(pid: str):
    """Full text for the reader: arXiv's HTML version rewritten for the app, or {"source": "pdf"}."""
    from . import fulltext
    if not fulltext.ok_pid(pid):
        raise HTTPException(400, "not an arXiv id")
    try:
        d = await fulltext.get(pid)
    except Exception as ex:
        log.info("fulltext %s failed: %r", pid, ex)
        raise HTTPException(502, "arXiv 暂时连不上，稍后再试")
    return JSONResponse(fulltext.public(pid, d))


# images inside the full text; SVG must never run scripts in this origin
_IMG_HEADERS = {"Cache-Control": "public, max-age=2592000", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
                "X-Content-Type-Options": "nosniff"}


@app.get("/api/ft/img/{pid:path}/{k}")
async def fulltext_img(pid: str, k: int):
    from . import fulltext
    if not fulltext.ok_pid(pid):
        raise HTTPException(400)
    try:
        r = await fulltext.image(pid, k)
    except Exception as ex:
        log.info("fulltext img %s/%s failed: %r", pid, k, ex)
        r = None
    if not r:
        raise HTTPException(404)
    return Response(r[0], media_type=r[1], headers=_IMG_HEADERS)


@app.get("/api/ft/pdf/{pid:path}")
async def fulltext_pdf(pid: str):
    from . import fulltext
    if not fulltext.ok_pid(pid):
        raise HTTPException(400)
    try:
        data = await fulltext.pdf(pid)
    except Exception as ex:
        log.info("fulltext pdf %s failed: %r", pid, ex)
        raise HTTPException(502, "arXiv 暂时连不上，稍后再试")
    if not data:
        raise HTTPException(404, "没有 PDF")
    return Response(data, media_type="application/pdf", headers={"Cache-Control": "private, max-age=2592000"})


@app.get("/api/img/{pid:path}")
async def img(pid: str):
    await figures.ensure([pid])          # no-op when the figure was already looked up
    data = await figures.image_bytes(pid)
    if not data:
        raise HTTPException(404)
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800"})


# ------------------------------------------------------------------ events / library

class EventIn(BaseModel):
    id: str
    kind: str            # view | skip | like | unlike | save | unsave | hide | unhide | comment | fig | read | link | share
    dwell: float | None = None
    text: str | None = None
    eid: str | None = None


FLAGS = {"like": ("liked", 1), "unlike": ("liked", 0), "save": ("saved", 1), "unsave": ("saved", 0),
         "hide": ("hidden", 1), "unhide": ("hidden", 0)}


@app.post("/api/event")
def event(e: EventIn):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with db.writer() as w:
        cur = w.execute("INSERT OR IGNORE INTO events(ts,id,kind,dwell,text,eid) VALUES(?,?,?,?,?,?)",
                        (now, e.id, e.kind, e.dwell, e.text, (e.eid or None) and e.eid[:40]))
        if not cur.rowcount:   # duplicate of an event already stored
            return {"ok": True, "dup": True}
        if e.kind in FLAGS or e.kind == "comment":
            w.execute("INSERT OR IGNORE INTO interactions(id, updated) VALUES(?,?)", (e.id, now))
        if e.kind in FLAGS:
            col, val = FLAGS[e.kind]
            extra = {"liked": ", liked_at=?", "saved": ", saved_at=?"}.get(col, "")
            args = [val, now] + ([now] if extra else []) + [e.id]
            w.execute(f"UPDATE interactions SET {col}=?, updated=?{extra} WHERE id=?", args)
        elif e.kind == "comment":
            w.execute("UPDATE interactions SET comment=?, updated=? WHERE id=?", ((e.text or "").strip() or None, now, e.id))
    return {"ok": True}


def _library(kind: str) -> list[dict]:
    cond = {"like": "liked=1", "save": "saved=1", "note": "comment IS NOT NULL AND comment!=''",
            "hidden": "hidden=1"}.get(kind, "liked=1 OR saved=1 OR (comment IS NOT NULL AND comment!='')")
    con = db.connect()
    ids = [r["id"] for r in con.execute(f"SELECT id FROM interactions WHERE {cond} ORDER BY updated DESC")]
    con.close()
    return rank.cards_for(ids)


@app.get("/api/library")
def library(kind: str = "all"):
    return {"cards": _library(kind)}


def _bibtex(c: dict) -> str:
    year = (c["published"] or "0000")[:4]
    last = (c["first_author"].split() or ["anon"])[-1]
    first_word = re.sub(r"[^A-Za-z]", "", (c["title"].split() or ["x"])[0]).lower()
    key = re.sub(r"[^A-Za-z0-9]", "", f"{last}{year}{first_word}")
    esc = lambda s: (s or "").replace("{", "\\{").replace("}", "\\}")
    lines = [f"@misc{{{key},", f"  title = {{{esc(c['title'])}}},", f"  author = {{{' and '.join(c['authors'])}}},",
             f"  year = {{{year}}},", f"  eprint = {{{c['id']}}},", "  archivePrefix = {arXiv},",
             f"  primaryClass = {{{c['primary']}}},", f"  url = {{{c['arxiv_url']}}},"]
    if c.get("doi"):
        lines.append(f"  doi = {{{c['doi']}}},")
    if c.get("venue"):
        lines.append(f"  note = {{{esc(c['venue'])}}},")
    return "\n".join(lines) + "\n}\n"


@app.get("/api/export")
def export(kind: str = "all", fmt: str = "bibtex"):
    cards = _library(kind)
    stamp = datetime.now().strftime("%Y%m%d")
    if fmt == "json":
        body, mt, ext = json.dumps(cards, ensure_ascii=False, indent=2), "application/json", "json"
    elif fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["arxiv_id", "title", "authors", "published", "venue", "citations", "liked", "saved", "note", "url"])
        for c in cards:
            w.writerow([c["id"], c["title"], "; ".join(c["authors"]), c["published"], c["venue"], c["citations"],
                        int(c["liked"]), int(c["saved"]), c["note"], c["arxiv_url"]])
        body, mt, ext = "﻿" + buf.getvalue(), "text/csv", "csv"
    elif fmt == "md":
        parts = [f"# PaperScroll 导出 {stamp}\n"]
        for c in cards:
            flags = " ".join(x for x, y in (("❤", c["liked"]), ("★", c["saved"])) if y)
            parts.append(f"## {c['title']} {flags}\n\n- arXiv: [{c['id']}]({c['arxiv_url']}) · {c['published']}"
                         + (f" · {c['venue']}" if c["venue"] else "")
                         + f"\n- Authors: {', '.join(c['authors'][:8])}{' et al.' if c['n_authors'] > 8 else ''}\n"
                         + (f"- 笔记: {c['note']}\n" if c["note"] else "")
                         + f"\n> {c['tldr']}\n\n{c['abstract']}\n")
        body, mt, ext = "\n".join(parts), "text/markdown", "md"
    else:
        body, mt, ext = "\n".join(_bibtex(c) for c in cards), "application/x-bibtex", "bib"
    return Response(body.encode("utf-8"), media_type=f"{mt}; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="paperscroll-{kind}-{stamp}.{ext}"'})


# ------------------------------------------------------------------ web UI

@app.get("/p/{pid:path}")
def share(pid: str):
    return RedirectResponse(f"/?p={pid}")


@app.get("/")
def index():
    from fastapi.responses import HTMLResponse
    return HTMLResponse(_index_html(), headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=config.WEB), name="web")


@app.exception_handler(Exception)
async def err(_req, ex):
    log.exception("unhandled")
    return JSONResponse({"error": repr(ex)}, status_code=500)
