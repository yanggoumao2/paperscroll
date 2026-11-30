"""Where the time of one feed batch goes (cProfile), on the sandbox's database copy."""
import cProfile, io, pstats, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from paperscroll import config  # noqa
config.DB_PATH = Path(tempfile.gettempdir()) / "paperscroll-sandbox" / "copy.db"
from paperscroll import rank, embed  # noqa
embed.INDEX.reload()
import inspect
print("feed signature:", inspect.signature(rank.feed) if hasattr(rank, "feed") else [n for n in dir(rank) if "feed" in n or "recommend" in n])
fn = rank.feed
for i in range(2):
    t = time.time(); fn(6) if "n" in str(inspect.signature(fn)) else fn(); print(f"run {i}: {time.time() - t:.2f}s")
pr = cProfile.Profile(); pr.enable(); fn(6); pr.disable()
s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats("cumulative").print_stats(28); print(s.getvalue()[:6000])
