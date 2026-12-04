"""Background pipeline: arXiv / other sources ingest -> local embeddings -> prune -> index reload -> Europe PMC
full-text lookup -> OpenAlex / S2 enrichment.
Runs once at startup if needed, then at the configured local times (default 12:35 and 23:30)."""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone

from . import arxiv, config, db, embed, enrich, openalex, sources

log = logging.getLogger("paperscroll.jobs")

STATUS: dict = {"state": "idle", "step": "", "ingest": "", "embed": "", "s2": "", "openalex": "", "last_sync": None,
                "last_error": None, "arxiv": "", "biorxiv": "", "medrxiv": "", "journal": "", "retry_at": None}
_stop = threading.Event()
_run_lock = threading.Lock()
# a fetch that failed (no network, arXiv / OpenAlex unreachable or rate-limiting) is retried after 10, 20, 40, 60 min
# instead of waiting for the next scheduled sync
_fails = 0
_retry_at: float | None = None
SOURCES = {"arxiv": "arXiv", "biorxiv": "bioRxiv", "medrxiv": "medRxiv", "journal": "期刊 / 会议"}


def _utc(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _unsynced() -> set[str]:
    synced = set(json.loads(db.kv_get("synced_cats") or "[]"))
    for c in json.loads(db.kv_get("synced_src") or "[]"):      # bioRxiv / medRxiv / journals ("biorxiv.*" = all)
        synced.add(c[:-2] if c.endswith(".*") else c)
    return set(config.load()["categories"]) - synced


def run_pipeline(full: bool = False) -> None:
    if not _run_lock.acquire(blocking=False):
        return
    global _retry_at
    _retry_at = None   # this run is the retry; a new one is scheduled if it fails too
    again = False
    try:
        cfg = config.load()
        cats = cfg["categories"]
        window = int(cfg["window_days"])
        now = datetime.now(timezone.utc)
        STATUS.update(state="running", last_error=None, retry_at=None, **{k: "" for k in SOURCES})

        all_cats = cats
        cats = [c for c in cats if sources.is_arxiv_cat(c)]   # bioRxiv / medRxiv / journals: sources.ingest_all below
        synced_cats = set(json.loads(db.kv_get("synced_cats") or "[]"))
        new_cats = [c for c in cats if c not in synced_cats]
        old_cats = [c for c in cats if c in synced_cats]
        con = db.connect()
        latest = con.execute("SELECT MAX(published) AS m FROM papers WHERE id NOT LIKE '%:%'").fetchone()["m"]
        con.close()

        STATUS["step"] = "arXiv"
        prog = lambda s: STATUS.__setitem__("ingest", s)
        # a failed source must not stop the others: the papers that did arrive are embedded and shown, and the
        # failed source is fetched again later (it stays out of synced_cats, so the next run backfills it)
        try:
            if new_cats:      # first run or newly added categories: backfill the whole window
                arxiv.ingest(new_cats, now - timedelta(days=window), now, progress=prog)
                db.kv_set("synced_cats", json.dumps(sorted(synced_cats | set(new_cats))))
            if old_cats:      # incremental: from 3 days before the newest paper we have
                since = (_utc(latest) - timedelta(days=3)) if (latest and not full) else now - timedelta(days=window)
                arxiv.ingest(old_cats, since, now, progress=prog)
        except Exception as ex:
            log.warning("arXiv ingest failed: %r", ex)
            STATUS["arxiv"] = f"失败：{ex}"[:160]
        STATUS["ingest"] = ""

        others = any(not sources.is_arxiv_cat(c) for c in all_cats)
        if others:
            STATUS["step"] = "bioRxiv / medRxiv / 期刊"
            sources.ingest_all(all_cats, window, full, progress=prog, status=STATUS)
            sources.tag_followed_venues()   # arXiv papers already here that were accepted at a followed venue

        # embed before anything slow: a paper can only be recommended once it has an embedding, so with only
        # journals followed the feed would stay empty until every later step finished
        STATUS["step"] = "embedding"
        embed.embed_pending(_stop, STATUS)

        STATUS["step"] = "pruning"
        cutoff = (now - timedelta(days=window + 2)).isoformat()
        venue_cut = (now - timedelta(days=max(window, sources.VENUE_DAYS) + 2)).isoformat()
        with db.writer() as w:   # journal / conference papers (and arXiv papers accepted at one) keep a year
            w.execute("DELETE FROM papers WHERE published < (CASE WHEN categories LIKE '%journal.%' THEN ? ELSE ? END) "
                      "AND id NOT IN (SELECT id FROM interactions WHERE liked=1 OR saved=1 OR comment IS NOT NULL)",
                      (venue_cut, cutoff))
        embed.INDEX.reload()
        from . import storage
        storage.housekeeping()   # figures, full texts, AI conversations: each within its limit

        STATUS["last_sync"] = datetime.now().isoformat(timespec="minutes")
        db.kv_set("last_sync", STATUS["last_sync"])

        if others:   # which papers Europe PMC has as full text (for figures and reading); not needed to recommend
            STATUS["step"] = "Europe PMC 全文"
            sources.resolve_fulltext(_stop, STATUS)

        STATUS["step"] = "OpenAlex"
        openalex.enrich_pending(_stop, STATUS)
        if others:
            sources.refresh_affiliations(_stop, STATUS)   # once: affiliations saved before parents were folded in
        embed.INDEX.reload()

        STATUS["step"] = "Semantic Scholar"
        enrich.enrich_pending(_stop, STATUS)
        if others:
            sources.tag_followed_venues()   # the enrichment just found more venues
        embed.INDEX.reload()   # citation/venue features changed
        failed = [f"{SOURCES[k]} {STATUS[k]}" for k in SOURCES if STATUS.get(k, "").startswith("失败")]
        if failed:
            STATUS.update(state="error", step="", last_error="；".join(failed))
            _schedule_retry()
        else:
            STATUS.update(state="idle", step="")
            _clear_retry()
            again = bool(_unsynced())   # categories were added while this run was going: fetch them now
        from . import trends
        trends.maybe_refresh()   # 领域风向: in the background, at most weekly (or when the chosen field changed)
    except Exception as ex:
        log.exception("pipeline failed")
        STATUS.update(state="error", step="", ingest="", last_error=f"{STATUS.get('step') or '同步'}：{ex}"[:200])
        _schedule_retry()
    finally:
        _run_lock.release()
    if again and not _stop.is_set():
        trigger()


def _schedule_retry() -> None:
    global _fails, _retry_at
    _fails += 1
    minutes = min(60, 10 * 2 ** (_fails - 1))
    _retry_at = time.time() + minutes * 60
    STATUS["retry_at"] = datetime.fromtimestamp(_retry_at).isoformat(timespec="minutes")
    log.info("sync failed (%d in a row): retrying in %d min", _fails, minutes)


def _clear_retry() -> None:
    global _fails, _retry_at
    _fails, _retry_at = 0, None
    STATUS["retry_at"] = None


def trigger(full: bool = False) -> bool:
    if _run_lock.locked():
        return False
    STATUS.update(state="running", step="准备中")   # at once, so a page that asked for the sync does not show the old error
    threading.Thread(target=run_pipeline, args=(full,), daemon=True).start()
    return True


def _scheduler() -> None:
    fired: set[str] = set()
    while not _stop.is_set():
        cfg = config.load()
        now = datetime.now()
        key = now.strftime("%Y-%m-%d %H:%M")
        if now.strftime("%H:%M") in cfg.get("sync_times", []) and key not in fired:
            fired.add(key)
            trigger()
        elif _retry_at is not None and time.time() >= _retry_at:
            trigger()
        _stop.wait(20)


def start() -> None:
    STATUS["last_sync"] = db.kv_get("last_sync")
    # loading a large library takes several seconds (about 15 s for 67k papers): do it in the background so the
    # server answers at once; /api/feed waits for it (INDEX.ready)
    threading.Thread(target=embed.INDEX.reload, name="index-load", daemon=True).start()
    threading.Thread(target=embed.model, daemon=True).start()   # warm the model so the first topic is fast
    threading.Thread(target=_scheduler, daemon=True).start()
    # catch up on start: never synced, categories changed, or last sync > 12 h ago
    last = STATUS["last_sync"]
    stale = (not last) or (datetime.now() - datetime.fromisoformat(last) > timedelta(hours=12))
    synced = set(json.loads(db.kv_get("synced_cats") or "[]"))
    profile = json.loads(db.kv_get("profile") or "{}")
    if not synced and not (profile.get("topic") or "").strip():
        # fresh install: the first-run page asks for the field (categories) first; saving it starts the sync
        log.info("waiting for the first-run setup before the first sync")
        return
    # 领域风向: brought up to date as soon as the library is loaded, without waiting for a sync (which can take long)
    from . import trends
    threading.Thread(target=lambda: embed.INDEX.ready.wait() and trends.maybe_refresh(), daemon=True).start()
    if stale or set(config.load()["categories"]) - synced:
        trigger()


def stop() -> None:
    _stop.set()
