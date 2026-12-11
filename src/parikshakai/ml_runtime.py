"""Set resource limits before importing any numerical library."""

import os

THREADS = 4
SEED = 42
THREAD_ENV = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")
for name in THREAD_ENV:
    os.environ[name] = str(THREADS)
