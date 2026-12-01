"""Local multilingual sentence embeddings (fastembed / ONNX, CPU) and the in-memory vector index."""
from __future__ import annotations

import logging
import threading

import numpy as np

from . import config, db

log = logging.getLogger("paperscroll.embed")

_model = None
_model_lock = threading.Lock()


IDLE_UNLOAD = 300   # seconds: the model (~0.5–1 GB in memory) is only needed while a sync embeds new papers
_last_use = 0.0


def _unload_when_idle() -> None:
    """Free the model a while after its last use; the next sync or topic change loads it again (a few seconds)."""
    global _model
    import gc
    import time
    while True:
        time.sleep(60)
        with _model_lock:
            if _model is not None and time.time() - _last_use > IDLE_UNLOAD:
                _model = None
                gc.collect()
                log.info("embedding model unloaded (idle)")


def model():
    global _model, _last_use
    import time
    with _model_lock:
        _last_use = time.time()
        if _model is None:
            if not getattr(model, "_watch", None):
                model._watch = threading.Thread(target=_unload_when_idle, daemon=True, name="embed-unload")
                model._watch.start()
            import os
            _pick_hf_endpoint()
            from fastembed import TextEmbedding
            # leave CPU headroom so the API stays responsive while a sync is embedding
            threads = max(1, (os.cpu_count() or 4) // 2)
            _model = TextEmbedding(config.EMBED_MODEL, cache_dir=str(config.MODEL_DIR), threads=threads)
        return _model


def _pick_hf_endpoint() -> None:
    """The model (~470 MB) is downloaded from Hugging Face on first use. Where huggingface.co is unreachable
    (mainland China), use the public mirror instead. Must run before huggingface_hub is imported."""
    import os
    if os.environ.get("HF_ENDPOINT") or any(config.MODEL_DIR.glob("*multilingual-MiniLM*")):
        return
    import httpx
    try:
        httpx.head("https://huggingface.co", timeout=5)
    except Exception:
        os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
        log.info("huggingface.co unreachable; downloading the model from hf-mirror.com")


def _norm(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return (v / np.maximum(n, 1e-9)).astype(np.float32)


def encode(texts: list[str]) -> np.ndarray:
    global _last_use
    import time
    out = _norm(np.array(list(model().embed(texts, batch_size=64)), dtype=np.float32))
    _last_use = time.time()   # a long batch counts as use until it ends
    return out


def doc_text(title: str, abstract: str) -> str:
    return f"{title}. {(abstract or '')[:1200]}"


def embed_pending(stop_event, status) -> int:
    con = db.connect()
    rows = con.execute("SELECT id, title, abstract FROM papers WHERE emb IS NULL").fetchall()
    con.close()
    total, done = len(rows), 0
    for i in range(0, total, 256):
        if stop_event.is_set():
            break
        chunk = rows[i:i + 256]
        vecs = encode([doc_text(r["title"], r["abstract"]) for r in chunk])
        with db.writer() as w:
            w.executemany("UPDATE papers SET emb=? WHERE id=?",
                          [(v.tobytes(), r["id"]) for v, r in zip(vecs, chunk)])
        done += len(chunk)
        status["embed"] = f"{done}/{total}"
    return done


class Index:
    """All embedded papers in the window as a matrix, plus per-paper ranking features."""

    def __init__(self):
        self.lock = threading.Lock()
        self.ready = threading.Event()   # set after the first load (startup loads it in the background)
        self.ids: list[str] = []
        self.pos: dict[str, int] = {}
        self.M = np.zeros((0, 384), dtype=np.float32)
        self.pub = np.zeros(0)          # unix seconds
        self.cites = np.zeros(0)
        self.accepted = np.zeros(0, dtype=np.float64)
        self.venue = np.zeros(0, dtype=bool)   # from a followed journal / conference: kept for VENUE_DAYS

    def reload(self) -> None:
        from datetime import datetime
        from .enrich import comment_venue
        from .tiers import lookup
        # row by row into preallocated arrays: reading all rows first held every embedding twice (~0.5 GB extra
        # at 90k papers), and the process kept that memory afterwards
        con = db.connect()
        n = con.execute("SELECT count(*) FROM papers WHERE emb IS NOT NULL").fetchone()[0]
        M = np.empty((n, 384), dtype=np.float32)
        pub, cites, acc, ven = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n, dtype=bool)
        ids = []
        i = 0
        for r in con.execute("SELECT id, emb, published, citations, comment, journal_ref, venue, oa_venue, categories "
                             "FROM papers WHERE emb IS NOT NULL"):
            if i >= n:   # added since the count
                break
            ids.append(r["id"])
            M[i] = np.frombuffer(r["emb"], dtype=np.float32)
            try:
                pub[i] = datetime.fromisoformat(r["published"].replace("Z", "+00:00")).timestamp()
            except Exception:
                pass
            cites[i] = r["citations"] or 0
            ven[i] = "journal." in (r["categories"] or "")
            cv, a = comment_venue(r["comment"], r["journal_ref"])
            src = cv or r["venue"] or r["oa_venue"] or ""
            t = lookup(src) if src else {}
            top = t.get("ccf") == "A" or t.get("core") == "A*"
            # 0 = preprint, 1 = accepted somewhere, 1.5 = CCF-A / CORE A* venue
            acc[i] = (1.5 if top else 1.0) if (a or r["venue"] or r["oa_venue"]) else 0.0
            i += 1
        con.close()
        if i < n:
            M, pub, cites, acc, ven = M[:i].copy(), pub[:i], cites[:i], acc[:i], ven[:i]
        with self.lock:
            self.ids = ids
            self.pos = {k: i for i, k in enumerate(ids)}
            self.M, self.pub, self.cites, self.accepted, self.venue = M, pub, cites, acc, ven
        self.ready.set()
        log.info("index reloaded: %d papers", len(ids))


INDEX = Index()
