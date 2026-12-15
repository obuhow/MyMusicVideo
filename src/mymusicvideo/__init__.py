"""MyMusicVideo research package.

Only the environment smoke checks exist at R1. Editing algorithms belong to
later stages and are intentionally not implemented here.
"""

from __future__ import annotations

import os

# Keep local multimedia workloads from oversubscribing CPU threads.
for _thread_var in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ.setdefault(_thread_var, "1")

__version__ = "0.1.0"

__all__ = ["__version__"]
