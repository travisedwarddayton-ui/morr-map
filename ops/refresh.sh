#!/usr/bin/env bash
# Refresh the map from new uploads. Idempotent end to end; every step skips what is current.
#   1. harvest new transcripts        (GPU-free)
#   2. embed new chunks               (needs the 4090: model.sh embed, then model.sh coder)
#   3. job records for new videos     (local LLM on :8000)
#   4. geocode new places, export     (Nominatim, 1 req/s)
# The service picks up data/map.json by mtime; no restart.
set -euo pipefail
LAKE=/mnt/projects/Deathstar-Lakehouse
HERE=/mnt/projects/dev/morr-map
cd "$LAKE" && .venv/bin/python etl/morr_harvest.py
if [ "${1:-}" = "--embed" ]; then
  bash /mnt/projects/dev/framework-graph/model.sh embed
  .venv/bin/python etl/morr_embed.py
  bash /mnt/projects/dev/framework-graph/model.sh coder
else
  echo "skipping embed (pass --embed to swap the card; new videos without vectors are still processed by the job graph)"
fi
cd "$HERE"
.venv/bin/python pipeline/run.py extract --concurrency 6
.venv/bin/python pipeline/run.py regeocode
.venv/bin/python pipeline/run.py export
curl -s http://127.0.0.1:8452/health
