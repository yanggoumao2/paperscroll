"""Check 领域风向 (trends.py) on a real library without writing to it.

Computes the directions (nothing is saved), checks that the numbers add up, then asks the recommender for 60 batches
with the result as its 领域风向 channel and reports how many trend cards came out and why.
Usage (point it at a library): PAPERSCROLL_DATA=<data folder> python server/dev/trends_check.py [category] [--reuse]
--reuse takes the result of the previous run (saved in the temp folder) instead of computing again.
"""
import sys as _sys, pathlib as _pl
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))

import json
import sys
import tempfile
import time
from collections import Counter

import numpy as np


def main():
    from paperscroll import config, db, rank, recsys, trends
    from paperscroll.embed import INDEX
    t = time.time()
    INDEX.reload()
    print(f"index {len(INDEX.ids)} papers, {time.time() - t:.0f}s")
    opts = trends.scope_options()
    print("fields:", ", ".join(f"{o['cat']}={o['n']}" for o in opts), "| auto:", trends.auto_scope(opts))
    keep = _pl.Path(tempfile.gettempdir()) / "paperscroll-trends-check.json"
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--reuse" in sys.argv and keep.exists():
        res = json.loads(keep.read_text(encoding="utf-8"))
    else:
        res = trends.compute(args[0] if args else None, step=lambda s: print("  ", s, flush=True))
        keep.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    print(f"\n{res['scope']}: {res['n']} papers in {res['seconds']}s; seen {res['seen']}, engaged {res['engaged']}; "
          f"weeks {res['weeks']} recent {res['recent']} prior {res['prior']}; stability {res['stability']}")

    # invariants
    C = res["coarse"]
    assert abs(sum(d["share"] for d in C) - 1) < 1e-6, "coarse shares must add up to 1"
    assert sum(d["n"] for d in C) == res["n"]
    assert sum(d["seen"] for d in C) == res["seen"]
    fine_n = sum(f["n"] for d in C for f in d["fine"])
    assert fine_n <= res["n"] and abs(fine_n / res["n"] - res["stability"]["fine_shown_share"]) < 1e-3
    seen = {r[0] for r in db.connect().execute("SELECT id FROM seen")}
    ch = res["channel"]
    assert not (set(c["id"] for c in ch) & seen), "channel papers must be ones you have not been shown"
    for d in C:
        for f in d["fine"]:
            assert f["stable"] and f["reproduced"] >= trends.SEEDS - 2
            for p in f["papers"]:
                assert p["id"] not in seen
    print("invariants ok\n")

    tag = lambda d: ",".join(d["flags"])
    feed = lambda d: d["seen"] / res["seen"] if res["seen"] else 0
    g = lambda d: f"{(d['growth'] - 1) * 100:+4.0f}%" if d["growth"] else "   - "
    for d in C:
        print(f"{d['share'] * 100:5.1f}% feed {feed(d) * 100:5.1f}%  {g(d)}  rep {d['reproduced']}/4  {d['label']:<45} {tag(d)}")
        for f in d["fine"]:
            kw = f["kw"]
            print(f"     {f['share'] * 100:5.1f}% feed {feed(f) * 100:5.1f}%  {g(f)}  {f['label']:<42} {tag(f):<14}"
                  f" [{kw['word']}: field {kw['field'] * 100:.1f}% kw-growth {kw.get('growth') or 0:.2f}]")
            if "blind" in f["flags"] or "rising" in f["flags"]:
                for p in f["papers"]:
                    print(f"          - {p['id']} {p['title'][:80]}")
    print(f"\nchannel: {len(ch)} papers from {len(set(c['label'] for c in ch))} directions")

    # the recommender with this channel (nothing is marked as seen: recsys.recommend does not write)
    trends.channel = lambda: ch
    p = rank.get_profile()
    win = int(config.load()["window_days"])
    kinds, n_trend, per_batch = Counter(), 0, []
    rng = np.random.default_rng(0)
    for _ in range(60):
        ids, exp, why = recsys.recommend(p, rank.topic_vector(p), rank.bm25_scores(p), 6, win, rank._excluded(), rng=rng)
        k = sum(1 for i in ids if why.get(i, {}).get("reason") == "trend")
        per_batch.append(k)
        for i in ids:
            if why.get(i, {}).get("reason") == "trend":
                kinds[(why[i]["kind"], why[i]["label"])] += 1
    print(f"trend cards per batch of 6 over 60 batches: {Counter(per_batch)} (max must be 1); "
          f"{sum(per_batch)} of {60 * 6} = {sum(per_batch) / 360 * 100:.0f}%")
    assert max(per_batch) <= 1
    for (kind, label), c in kinds.most_common():
        print(f"   {c:3d}  {kind:<7} {label}")
    print("last trend share per card:", recsys.LAST.get("trend_share"))


if __name__ == "__main__":
    main()
