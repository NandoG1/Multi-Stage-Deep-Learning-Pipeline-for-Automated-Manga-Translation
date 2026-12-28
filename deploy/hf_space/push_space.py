"""Assemble the Space repo from this project and push it (run from the laptop; again after each change).

    hf auth login                      # token with write access
    backend/env/Scripts/python.exe deploy/hf_space/push_space.py --space <user>/manga-translator [--create]

Space layout: Dockerfile, README.md, start.sh, download_models.py, backend/ (code only) and
frontend/ (sources only). Never pushed: model files, virtualenvs, node_modules, builds, and the
.env / .env.local files (they hold development secrets and API keys); the Space gets its settings
from its Variables and Secrets.
"""
import argparse
import shutil
import tempfile
from pathlib import Path

from huggingface_hub import HfApi

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SKIP = {"env", "venv", ".venv", "models", "third_party", "__pycache__", ".pytest_cache", "node_modules", ".next",
        ".env", ".env.local", ".env.development.local", ".env.production.local", "tsconfig.tsbuildinfo", ".git"}


def ignore(_dir, names):
    return [n for n in names if n in SKIP or n.endswith((".pyc", ".log"))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--space", required=True, help="user/name of the Space")
    ap.add_argument("--create", action="store_true", help="create the Space (Docker SDK, private) if missing")
    # A Docker Space on the free cpu-basic hardware needs a PRO subscription (HTTP 402), so the Space
    # is created directly on a paid GPU; billing (per minute while Starting or Running) needs a payment method.
    ap.add_argument("--hardware", default="t4-medium", help="hardware when creating the Space (t4-small, t4-medium, ...)")
    ap.add_argument("--sleep-time", type=int, default=3600, help="seconds without visitors before the Space sleeps")
    ap.add_argument("--dry-run", metavar="DIR", help="only assemble the Space files into DIR, push nothing")
    args = ap.parse_args()
    api = HfApi()
    if args.create and not args.dry_run:
        api.create_repo(args.space, repo_type="space", space_sdk="docker", private=True, exist_ok=True,
                        space_hardware=args.hardware, space_sleep_time=args.sleep_time)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        shutil.copytree(ROOT / "backend", stage / "backend", ignore=ignore)
        shutil.copytree(ROOT / "frontend", stage / "frontend", ignore=ignore)
        for name in ("Dockerfile", "start.sh", "download_models.py"):
            shutil.copy(HERE / name, stage / name)
        shutil.copy(HERE / "README_space.md", stage / "README.md")
        # Windows checkouts may have CRLF line ends; bash in the container needs LF
        script = stage / "start.sh"
        script.write_bytes(script.read_bytes().replace(b"\r\n", b"\n"))
        leaked = [p for p in stage.rglob("*") if p.name.startswith(".env") or p.suffix in (".pt", ".onnx", ".safetensors")]
        if leaked:
            raise SystemExit(f"refusing to push secrets or model files: {leaked}")
        if args.dry_run:
            shutil.copytree(stage, args.dry_run, dirs_exist_ok=True)
            print("assembled in", args.dry_run)
            return
        api.upload_folder(repo_id=args.space, repo_type="space", folder_path=stage,
                          delete_patterns=["backend/**", "frontend/**"], commit_message="Deploy from project")
    print("pushed:", f"https://huggingface.co/spaces/{args.space}")


if __name__ == "__main__":
    main()
