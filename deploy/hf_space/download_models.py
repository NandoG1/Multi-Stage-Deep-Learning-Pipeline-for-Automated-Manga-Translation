"""Download the backend model files from the private model repo into backend/models (Space start).

Needs the Space variable MODELS_REPO (e.g. "user/manga-app-models") and the secret HF_TOKEN with
read access to it. The Space disk is not persistent, so this runs on every start (about 1 GB).
"""
import os
import sys
from pathlib import Path

from huggingface_hub import snapshot_download

repo = os.environ.get("MODELS_REPO")
if not repo:
    sys.exit("Set the Space variable MODELS_REPO to the private model repo (user/name).")
target = Path(__file__).resolve().parent / "backend" / "models"
snapshot_download(repo_id=repo, repo_type="model", local_dir=target, token=os.environ.get("HF_TOKEN"))
print("[models]", ", ".join(sorted(p.name for p in target.iterdir() if not p.name.startswith("."))), flush=True)
