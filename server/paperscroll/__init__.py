"""PaperScroll server."""
import os as _os

# numpy's OpenBLAS reserves ~32 MB per thread at import (750 MB on a 24-thread CPU), in every process including the
# PDF helper. The index is one matrix-vector product per feed: a few threads are as fast. Must be set before numpy.
_os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")

__version__ = "0.6.1"
