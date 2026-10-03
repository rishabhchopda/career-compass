# gunicorn.conf.py – Render Free Tier (512 MB RAM)
#
# IMPORTANT RAM ACCOUNTING (measured on this codebase):
#   Flask + PyMuPDF + psycopg (baseline):  ~34 MB tracemalloc / ~70 MB RSS
#   + scikit-learn:                         ~99 MB tracemalloc / ~130 MB RSS
#   + sentence-transformers lib only:      ~257 MB tracemalloc / ~270 MB RSS
#   + all-MiniLM-L6-v2 model weights:     +90 MB RSS (PyTorch C-heap, not in
#                                          tracemalloc -- confirmed by model
#                                          file size + inference benchmarks)
#   TOTAL with ML model:                   ~380-430 MB RSS per worker
#
# With 2 workers the total would be 760-860 MB -> OOM kill on Render.
# With 1 worker (--preload) the model loads once in the master and COW-forks
# to the single worker -> stays within ~430-480 MB.
#
# The ML_MODEL_DISABLED=1 env var (set in render.yaml) prevents the
# sentence-transformer model from loading at startup.  It is loaded lazily on
# the first /api/job-match request and unloaded after use via gc.collect().
# The TF-IDF fallback in resume_intelligence.py handles the period before the
# first load.

import multiprocessing
import os

# Bind to Render's dynamic PORT (default 10000)
port = os.environ.get("PORT", "10000")
bind = f"0.0.0.0:{port}"

# Single worker to stay within 512 MB.  Adjust to 2 only after
# confirming < 200 MB RSS under load (requires paid Render tier).
workers = 1

# Preload: master loads the app once; worker COW-forks from it.
# Saves ~30-50 MB per extra worker if we ever add one.
preload_app = True

# Restart worker after N requests to shed any gradual memory growth.
max_requests = 500
max_requests_jitter = 50

# Tune timeouts for cold first-request ML load (~8s measured)
timeout = 120
graceful_timeout = 30
keepalive = 5

# Logging
accesslog = "-"
errorlog = "-"
loglevel = "info"

# Worker class (sync is fine for CPU-bound PDF parsing; no async needed)
worker_class = "sync"
