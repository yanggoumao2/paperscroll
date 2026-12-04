"""领域风向: what the field publishes, compared with what the feed shows you.

The recommender learns what you like, so it keeps showing more of it; after a while the feed is a poor picture of
the field. This module looks at every paper of one arXiv category (the field), not only the ones you were shown:

1. Directions. The field's papers (their stored MiniLM embeddings) are split into about 8 broad directions with
   spherical k-means, keeping the tightest of 10 restarts; each broad direction is then split again by its share
   of the field (about 24 fine directions in all). The whole split is repeated with 5 seeds and a fine direction is
   shown only when at least 3 of the other 4 runs reproduce it (Jaccard >= 0.7). On a robotics library this kept the
   broad split at ARI 0.97 between seeds, where a single k-means run with 24 clusters reached about 0.5.
2. Per direction: share of the field, share of what the feed showed you (exposure = the ratio of the two), growth
   (share in the last 4 complete weeks over the 8 before, with a binomial z score), the words that set it apart
   (c-TF-IDF), and a model-free check: the same numbers for its top word, counted directly in titles/abstracts.
3. Flags: 盲区 (a direction at least as large as average that you see less than half as often as the field
   publishes it), 看多了 (2.5 times or more), 升温 / 降温 (z >= 2, a change of at least 20%, and the keyword
   check pointing the same way).
4. Entry papers: in blind-spot and rising directions, unseen papers close to the direction's centre, preferring
   cited, accepted and survey papers. They feed the 领域风向 channel of the recommender (recsys.py), a small fixed
   share of the feed.

Computed in the background after a sync when the last result is a week old, or on request; about a minute for
10k papers on a laptop CPU. Numpy only, no network.
"""
from __future__ import annotations

import json
import logging
import math
import re
import threading
import time
from collections import Counter
from datetime import datetime, timedelta

import numpy as np

from . import config, db
from .embed import INDEX

log = logging.getLogger("paperscroll.trends")

SEEDS = 5
RESTARTS = 10
COARSE = 8
FINE = 24
REPRO_JACCARD = 0.7
MIN_PAPERS = 600
MAX_PAPERS = 40000          # newest first beyond this (cs.LG / cs.CV can be large)
MIN_SEEN = 30               # below this the exposure numbers say nothing yet
STALE_S = 7 * 86400
RESULT_VERSION = 2          # results saved by an older version are computed again
ENGAGE_KINDS = ("read", "link", "fig", "like", "comment", "share")

STATE: dict = {"state": "idle", "step": "", "error": None}
_lock = threading.Lock()
_channel_cache: dict = {"t": 0.0, "v": None}

STOP = set("""a an the and or of for in on to with without by from via using use used based towards toward into over under
than this that these those is are be been being we our their its as at it new novel approach method methods model models
paper study learning beyond through large scale efficient robust improving improved simple general can do does what
when where how why your you all one two unified framework data task tasks system systems deep neural network networks
bridging rethinking revisiting enabling leveraging scalable aware driven guided free zero-shot end-to-end which while
also such both each more most however only not no other their them they has have had was were will would could
should may might between across within among results show shows propose proposed present presents introduce existing
performance state-of-the-art sota experiments extensive demonstrate achieves achieve significantly outperforms
problem problems work approaches techniques address challenge challenges key first further thus then there here
whether often well high low different various several many even specific given set recent recently
code available https github com previous prior current wide range time real potential limited lead leading
but yet increasingly every give gives still remains remain rather require requires required requiring enable enables
allow allows allowing making make makes""".split())
PHRASE = {"unmanned aerial": "UAVs", "aerial vehicles": "UAVs", "world action": "World Action Models",
          "latent world": "Latent World Models", "world model": "World Models", "world models": "World Models"}
ACRONYM = {"vla": "VLA", "vlas": "VLAs", "vln": "VLN", "uav": "UAV", "uavs": "UAVs", "mpc": "MPC", "llm": "LLM",
           "llms": "LLMs", "vlm": "VLM", "vlms": "VLMs", "slam": "SLAM", "lidar": "LiDAR", "rl": "RL", "3d": "3D",
           "2d": "2D", "wam": "WAM", "wams": "WAMs", "imu": "IMU", "hri": "HRI", "gnss": "GNSS", "sim-to-real": "Sim-to-Real"}
SURVEY = re.compile(r"\b(survey|a review|review of|systematic review|overview of|tutorial)\b|^position:", re.I)


# ---------------------------------------------------------------- clustering

def _kmeans(X: np.ndarray, k: int, seed: int, iters: int = 40) -> np.ndarray:
    """Spherical k-means with k-means++ seeding (on a sample); returns the assignment."""
    rng = np.random.default_rng(seed)
    samp = X[rng.choice(len(X), min(len(X), 20000), replace=False)]
    C = [samp[rng.integers(len(samp))]]
    dmin = 1 - samp @ C[0]
    for _ in range(1, k):
        p = np.maximum(dmin, 0) ** 2
        if p.sum() <= 0:
            break
        c = samp[rng.choice(len(samp), p=p / p.sum())]
        C.append(c)
        dmin = np.minimum(dmin, 1 - samp @ c)
    C = np.array(C)
    for _ in range(iters):
        a = np.argmax(X @ C.T, axis=1)
        new = np.zeros_like(C)
        np.add.at(new, a, X)
        n = np.linalg.norm(new, axis=1, keepdims=True)
        empty = n[:, 0] < 1e-9
        new[~empty] /= n[~empty]
        new[empty] = C[empty]
        if np.abs(new - C).max() < 1e-5:
            break
        C = new
    return np.argmax(X @ C.T, axis=1)


def _tightness(X: np.ndarray, a: np.ndarray) -> float:
    return float(sum(np.linalg.norm(X[a == j].sum(0)) for j in np.unique(a)))


def _best(X: np.ndarray, k: int, seed: int) -> np.ndarray:
    """The tightest of RESTARTS k-means runs: one run lands in a different local optimum each time."""
    best, best_o = None, -1.0
    for r in range(RESTARTS):
        a = _kmeans(X, k, seed * 1000 + r)
        o = _tightness(X, a)
        if o > best_o:
            best, best_o = a, o
    return best


def _nested(X: np.ndarray, coarse: int, fine: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    a = _best(X, coarse, seed)
    out = np.zeros(len(X), int)
    nxt = 0
    for c in range(coarse):
        m = np.where(a == c)[0]
        kc = max(1, round(fine * len(m) / len(X)))
        sub = _best(X[m], kc, seed) if kc > 1 and len(m) > 3 * kc else np.zeros(len(m), int)
        out[m] = nxt + sub
        nxt += kc
    return a, out


def _jaccard(x: np.ndarray, y: np.ndarray) -> float:
    return float((x & y).sum() / max(1, (x | y).sum()))


def _reproduced(a0: np.ndarray, others: list[np.ndarray]) -> dict[int, int]:
    """For each group of the first run: in how many other runs a group matches it with Jaccard >= 0.7."""
    out = {}
    for j in np.unique(a0):
        m = a0 == j
        out[int(j)] = sum(max(_jaccard(m, o == c) for c in np.unique(o[m])) >= REPRO_JACCARD for o in others)
    return out


def _ari(a: np.ndarray, b: np.ndarray) -> float:
    """Adjusted Rand index (agreement of two splits, 1 = identical, 0 = chance)."""
    _, ia = np.unique(a, return_inverse=True)
    _, ib = np.unique(b, return_inverse=True)
    T = np.zeros((ia.max() + 1, ib.max() + 1))
    np.add.at(T, (ia, ib), 1)
    c2 = lambda x: x * (x - 1) / 2
    s, sa, sb, n = c2(T).sum(), c2(T.sum(1)).sum(), c2(T.sum(0)).sum(), c2(len(a))
    e = sa * sb / n if n else 0
    mx = (sa + sb) / 2
    return float((s - e) / (mx - e)) if mx != e else 1.0


# ---------------------------------------------------------------- text

def _toks(text: str) -> list[str]:
    out, prev = [], None
    for t in re.findall(r"[a-z][a-z0-9\-]+", (text or "").lower()):
        if len(t) < 3 or t in STOP:
            prev = None
            continue
        out.append(t)
        if prev:
            out.append(prev + " " + t)
        prev = t
    return out


def _pretty(term: str) -> str:
    """"autonomous driving" -> "Autonomous Driving", "vla" -> "VLA", "vision-language-action vla" -> "VLA"."""
    if term in PHRASE:
        return PHRASE[term]
    ws = term.split()
    if len(ws) == 2:   # a phrase followed (or preceded) by its own acronym: keep the acronym
        for a, b in (ws, ws[::-1]):
            if a in ACRONYM and "".join(p[:1] for p in re.split(r"[- ]", b)) == a.rstrip("s"):
                return ACRONYM[a]
    return " ".join(ACRONYM.get(w, "-".join(p[:1].upper() + p[1:] for p in w.split("-"))) for w in ws)


def _pick_name(ranked: list[str], sc: dict, tf: Counter, n: int) -> tuple[str, str]:
    """A name people can read: the most telling two-word phrase near the top ("autonomous driving"); if there is none,
    the top word with the next one that is not part of it ("contact · dexterous"). Returns (name, its raw term)."""
    if not ranked:
        return "—", ""
    top = sc[ranked[0]]
    phrases = [t for t in ranked[:15] if " " in t and tf[t] / n >= 0.06 and sc[t] >= 0.35 * top]
    if phrases:
        return _pretty(phrases[0]), phrases[0]
    raw = ranked[0]
    if raw in ACRONYM:
        return ACRONYM[raw], raw
    second = next((t for t in ranked[1:6] if " " not in t and t not in raw and raw not in t), None)
    return (f"{_pretty(raw)} · {_pretty(second)}" if second else _pretty(raw)), raw


def _name_directions(ds: list[dict]) -> None:
    """Give two directions with the same name a second word, so the page never lists the same name twice."""
    seen: Counter = Counter(d["name"] for d in ds)
    for d in ds:
        if seen[d["name"]] > 1:
            extra = next((t for t in d["terms"] if t not in d["_raw"] and d["_raw"] not in t), None)
            if extra:
                d["name"] = f"{d['name']} · {_pretty(extra)}"
    for d in ds:
        d["label"] = d["name"]
        d.pop("_raw", None)


def _week(s: str | None):
    try:
        d = datetime.fromisoformat((s or "")[:10])
    except ValueError:
        return None
    return (d - timedelta(days=d.weekday())).date()


# ---------------------------------------------------------------- scope

def _cats(s: str | None) -> list[str]:
    return (s or "").replace(",", " ").split()


_opt_cache: dict = {"t": 0.0, "key": None, "v": []}


def scope_options() -> list[dict]:
    """arXiv categories you follow, with how many embedded papers each has (primary or cross-listed)."""
    from .sources import is_arxiv_cat
    follow = [c for c in config.load()["categories"] if is_arxiv_cat(c)]
    if not follow:
        return []
    key = (tuple(follow), len(INDEX.ids))
    if _opt_cache["key"] == key and time.time() - _opt_cache["t"] < 600:
        return _opt_cache["v"]
    cnt: Counter = Counter()
    con = db.connect()
    for r in con.execute("SELECT categories FROM papers WHERE emb IS NOT NULL AND id NOT LIKE '%:%'"):
        cnt.update(c for c in set(_cats(r[0])) if c in follow)
    con.close()
    v = [{"cat": c, "n": cnt[c]} for c in sorted(follow, key=lambda c: -cnt[c]) if cnt[c] >= MIN_PAPERS]
    _opt_cache.update(t=time.time(), key=key, v=v)
    return v


def auto_scope(options: list[dict] | None = None) -> str | None:
    """The category most of your read / liked papers come from; else the largest one you follow."""
    options = options if options is not None else scope_options()
    ok = {o["cat"] for o in options}
    if not ok:
        return None
    con = db.connect()
    rows = con.execute(f"""SELECT p.primary_cat FROM papers p WHERE p.id IN (
                             SELECT id FROM events WHERE kind IN ({','.join('?' * len(ENGAGE_KINDS))})
                             UNION SELECT id FROM interactions WHERE liked=1 OR saved=1)""", ENGAGE_KINDS).fetchall()
    if len(rows) < 10:   # too little reading yet: what the feed showed
        rows = con.execute("SELECT p.primary_cat FROM seen s JOIN papers p ON p.id=s.id").fetchall()
    con.close()
    c = Counter(r[0] for r in rows if r[0] in ok)
    return c.most_common(1)[0][0] if c else options[0]["cat"]


# ---------------------------------------------------------------- compute

def compute(scope: str | None = None, step=lambda s: None) -> dict:
    t0 = time.time()
    step("准备数据")
    options = scope_options()
    scope = scope or auto_scope(options)
    if not scope:
        raise ValueError(f"没有论文数达到 {MIN_PAPERS} 篇的 arXiv 类别")
    if not INDEX.ready.is_set():
        INDEX.ready.wait(120)
    with INDEX.lock:
        pos, M, cites, acc = INDEX.pos, INDEX.M, INDEX.cites, INDEX.accepted
    con = db.connect()
    rows = []
    for r in con.execute("SELECT id, title, abstract, categories, published FROM papers "
                         "WHERE id NOT LIKE '%:%' AND categories LIKE ? ORDER BY published DESC", (f"%{scope}%",)):
        if scope in _cats(r["categories"]) and r["id"] in pos:
            rows.append(r)
        if len(rows) >= MAX_PAPERS:
            break
    seen = {r[0] for r in con.execute("SELECT id FROM seen")}
    eng = {r[0] for r in con.execute(f"SELECT id FROM events WHERE kind IN ({','.join('?' * len(ENGAGE_KINDS))})",
                                     ENGAGE_KINDS)}
    eng |= {r[0] for r in con.execute("SELECT id FROM interactions WHERE liked=1 OR saved=1 "
                                      "OR (comment IS NOT NULL AND comment!='')")}
    con.close()
    N = len(rows)
    if N < MIN_PAPERS:
        raise ValueError(f"{scope} 只有 {N} 篇论文，至少需要 {MIN_PAPERS} 篇")
    ids = [r["id"] for r in rows]
    P = np.array([pos[i] for i in ids])
    X = M[P]
    S = np.array([i in seen for i in ids])
    E = np.array([i in eng for i in ids])
    TT = [set(_toks(f"{r['title']} {r['title']} {(r['abstract'] or '')[:700]}")) for r in rows]
    title = [r["title"] or "" for r in rows]

    wk = [_week(r["published"]) for r in rows]
    cnt = Counter(w for w in wk if w)
    med = float(np.median(list(cnt.values()))) if cnt else 0
    weeks = sorted(w for w, n in cnt.items() if n >= 0.6 * med)
    has_growth = len(weeks) >= 8
    RW, PW = set(weeks[-4:]), set(weeks[-12:-4])
    recent = np.array([w in RW for w in wk]) if has_growth else np.zeros(N, bool)
    prior = np.array([w in PW for w in wk]) if has_growth else np.zeros(N, bool)
    nR, nP, nS = int(recent.sum()), int(prior.sum()), int(S.sum())

    coarse_k = COARSE if N >= 2000 else max(3, N // 250)
    fine_k = min(FINE, max(coarse_k, N // 150))
    runs = []
    for s in range(SEEDS):
        step(f"划分方向 {s + 1}/{SEEDS}")
        runs.append(_nested(X, coarse_k, fine_k, s))
    a_c, a_f = runs[0]
    rep_c = _reproduced(a_c, [r[0] for r in runs[1:]])
    rep_f = _reproduced(a_f, [r[1] for r in runs[1:]])
    ari_c = float(np.mean([_ari(a_c, r[0]) for r in runs[1:]]))
    ari_f = float(np.mean([_ari(a_f, r[1]) for r in runs[1:]]))

    step("整理结果")
    df: Counter = Counter()
    for t in TT:
        df.update(t)
    judge = nS >= MIN_SEEN

    def describe(m: np.ndarray, k: int) -> dict:
        n = int(m.sum())
        tf: Counter = Counter()
        for i in np.where(m)[0]:
            tf.update(TT[i])
        sc = {t: c / n * math.log(N / df[t]) for t, c in tf.items() if c >= 5 and c / n >= 0.05}
        ranked = sorted(sc, key=lambda t: -sc[t])
        name, raw = _pick_name(ranked, sc, tf, n)
        terms: list[str] = []
        for t in ranked:
            if not any(t in x or x in t for x in terms):
                terms.append(t)
            if len(terms) == 5:
                break
        share = n / N
        seen_n = int((m & S).sum())
        d = {"n": n, "share": share, "seen": seen_n, "engaged": int((m & E).sum()), "terms": terms,
             "name": name, "_raw": raw,
             "exposure": (seen_n / nS / share) if nS else None, "growth": None, "z": None}
        kw = terms[0] if terms else None
        has = np.array([kw in t for t in TT]) if kw else np.zeros(N, bool)
        d["kw"] = {"word": kw, "field": float(has.mean()), "feed": float((has & S).sum() / nS) if nS else None}
        if has_growth and nR and nP:
            sR, sP = (m & recent).sum() / nR, (m & prior).sum() / nP
            d["growth"] = float(sR / sP) if sP else None
            d["z"] = float((sR - sP) / math.sqrt(max(sP * (1 - sP), 1e-9) / nR))
            kR, kP = (has & recent).sum() / nR, (has & prior).sum() / nP
            d["kw"]["growth"] = float(kR / kP) if kP else None
        flags = []
        kwg = d["kw"].get("growth")
        if d["z"] is not None and d["growth"]:
            if d["z"] >= 2 and d["growth"] >= 1.2 and (kwg is None or kwg >= 1.05):
                flags.append("rising")
            elif d["z"] <= -2 and d["growth"] <= 1 / 1.2 and (kwg is None or kwg <= 0.95):
                flags.append("falling")
        if judge and d["exposure"] is not None:
            if share >= 1 / k and d["exposure"] < 0.5:
                flags.append("blind")
            elif d["exposure"] >= 2.5 and seen_n >= 5:
                flags.append("over")
        d["flags"] = flags
        # entry papers: near the centre, not shown to you yet; cited / accepted / surveys first
        idx = np.where(m)[0]
        c = X[idx].sum(0)
        c /= max(np.linalg.norm(c), 1e-9)
        sim = X[idx] @ c
        cand = [i for i in idx[np.argsort(-sim)][: max(40, n // 3)] if not S[i]]
        score = {i: 2.0 * float(X[i] @ c) + 0.35 * math.log1p(float(cites[P[i]])) + 0.3 * float(acc[P[i]] > 0)
                 + 0.4 * bool(SURVEY.search(title[i])) for i in cand}
        top = sorted(cand, key=lambda i: -score[i])
        d["papers"] = [{"id": ids[i], "title": title[i], "cites": int(cites[P[i]]), "accepted": bool(acc[P[i]] > 0),
                        "survey": bool(SURVEY.search(title[i]))} for i in top[:3]]
        d["_pool"] = [ids[i] for i in top[:15]]
        return d

    coarse = []
    for j in np.unique(a_c):
        d = describe(a_c == j, coarse_k)
        d.update(id=int(j), reproduced=rep_c[int(j)], fine=[])
        coarse.append(d)
    _name_directions(coarse)
    byid = {d["id"]: d for d in coarse}
    hidden = 0
    shown = []
    for j in np.unique(a_f):
        m = a_f == j
        d = describe(m, fine_k)
        d.update(id=int(j), reproduced=rep_f[int(j)], stable=rep_f[int(j)] >= SEEDS - 2)
        parent = Counter(a_c[m]).most_common(1)[0][0]
        if d["stable"]:
            byid[int(parent)]["fine"].append(d)
            shown.append(d)
        else:
            hidden += d["n"]
    _name_directions(shown)
    channel = []
    for d in shown:
        # rising directions you already see plenty of (VLA for a VLA reader) are not news to you
        seen_enough = "over" in d["flags"] or (judge and (d["exposure"] or 0) >= 1)
        kind = "blind" if "blind" in d["flags"] else ("rising" if "rising" in d["flags"] and not seen_enough else None)
        if kind:
            channel += [{"id": p, "label": d["label"], "kind": kind} for p in d["_pool"]]
    for d in coarse + shown:
        d.pop("_pool", None)
    for d in coarse:
        d["fine"].sort(key=lambda x: -x["share"])
    coarse.sort(key=lambda d: -d["share"])
    log.info("trends for %s: %d papers, %.0f s", scope, N, time.time() - t0)
    return {"scope": scope, "n": N, "computed_at": datetime.now().isoformat(timespec="minutes"),
            "seconds": round(time.time() - t0, 1),
            "weeks": [str(weeks[0]), str(weeks[-1])] if weeks else None,
            "recent": [str(min(RW)), str(max(RW))] if has_growth else None,
            "prior": [str(min(PW)), str(max(PW))] if has_growth else None,
            "seen": nS, "engaged": int(E.sum()), "judge": judge,
            "stability": {"coarse_ari": round(ari_c, 3), "fine_ari": round(ari_f, 3),
                          "fine_shown_share": round(1 - hidden / N, 3)},
            "coarse": coarse, "channel": channel}


# ---------------------------------------------------------------- state, background runs

def cached() -> dict | None:
    raw = db.kv_get("trends")
    try:
        cur = json.loads(raw) if raw else None
    except ValueError:
        return None
    return cur if cur and cur.get("version") == RESULT_VERSION else None


def chosen_scope() -> str | None:
    return db.kv_get("trends_scope") or None


def _run(scope: str | None) -> None:
    try:
        STATE.update(state="running", step="准备数据", error=None)
        res = compute(scope, step=lambda s: STATE.__setitem__("step", s))
        res["auto"] = scope is None
        res["version"] = RESULT_VERSION
        db.kv_set("trends", json.dumps(res, ensure_ascii=False))
        _channel_cache["t"] = 0.0
        STATE.update(state="idle", step="")
    except ValueError as ex:   # not enough papers yet: said on the page, no traceback needed
        log.info("trends not computed: %s", ex)
        STATE.update(state="error", step="", error=str(ex)[:200])
    except Exception as ex:
        log.exception("trends failed")
        STATE.update(state="error", step="", error=str(ex)[:200])
    finally:
        _lock.release()


def refresh(scope: str | None = None) -> bool:
    """Start a background computation; scope=None follows your reading. False if one is already running."""
    if not _lock.acquire(blocking=False):
        return False
    STATE.update(state="running", step="准备数据", error=None)
    threading.Thread(target=_run, args=(scope,), daemon=True, name="trends").start()
    return True


def set_scope(scope: str | None) -> None:
    db.kv_set("trends_scope", scope or "")


def maybe_refresh() -> None:
    """After a sync: recompute when there is no result yet, it is a week old, or the chosen field changed."""
    cur = cached()
    want = chosen_scope()
    stale = not cur or (time.time() - datetime.fromisoformat(cur["computed_at"]).timestamp() > STALE_S)
    if stale or (want and cur.get("scope") != want):
        refresh(want)


def channel() -> list[dict]:
    """Candidate papers for the recommender's 领域风向 channel (cached for a minute)."""
    if time.time() - _channel_cache["t"] > 60:
        cur = cached()
        _channel_cache.update(t=time.time(), v=(cur or {}).get("channel") or [])
    return _channel_cache["v"]


def view() -> dict:
    """For the 风向 page: the last result (without the channel list), progress and the fields to choose from."""
    cur = cached()
    if cur:
        cur = {k: v for k, v in cur.items() if k != "channel"}
    return {"result": cur, "status": dict(STATE), "scope": chosen_scope(), "options": scope_options()}
