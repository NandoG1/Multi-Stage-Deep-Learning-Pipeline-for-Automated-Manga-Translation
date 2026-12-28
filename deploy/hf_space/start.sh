#!/usr/bin/env bash
# Container entry point of the Hugging Face Space.
set -euo pipefail
cd /home/user/app

echo "[start] downloading models from ${MODELS_REPO:-<MODELS_REPO not set>}"
python download_models.py

python - <<'PY'
import torch
print("[start] GPU:", torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none (CPU only)", flush=True)
PY

# One worker: every model is loaded once per process and there is one GPU. Threads serve status
# polls and other requests while a translation job runs in the background.
cd /home/user/app/backend
gunicorn --workers 1 --threads 8 --timeout 300 --bind 127.0.0.1:5000 \
    --access-logfile - --error-logfile - run:application &
BACKEND=$!

cd /home/user/app/frontend
node node_modules/next/dist/bin/next start --port 7860 --hostname 0.0.0.0 &
FRONTEND=$!

# if either process stops, stop the container so the Space restarts it
wait -n "$BACKEND" "$FRONTEND"
echo "[start] a process exited; stopping" >&2
exit 1
