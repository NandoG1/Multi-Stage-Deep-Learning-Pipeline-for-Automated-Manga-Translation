"""Upload the backend model files to a PRIVATE Hugging Face model repo (run once from the laptop).

    hf auth login                      # token with write access
    backend/env/Scripts/python.exe deploy/hf_space/upload_models.py --repo <user>/manga-app-models

The repo stays private: the detector, OCR, GATv2, identity and balloon models were trained on
Manga109, whose license does not allow redistribution. The Space downloads them at start with
its HF_TOKEN secret (download_models.py).
"""
import argparse
from pathlib import Path

from huggingface_hub import CommitOperationAdd, HfApi

MODELS = Path(__file__).resolve().parents[2] / "backend" / "models"
FILES = ["best.pt", "encoder_model_quantized.onnx", "decoder_model_quantized.onnx", "generator_fp16.safetensors",
         "manga_gatv2_speaker_attributor.pt", "identity/*", "balloon_seg/*"]
# The backend on the Space loads TAGGER_NAME; the newest tagger may have another name on the laptop.
TAGGER_NAME = "tagger_fp16.safetensors"
TAGGER_FILES = ["tagger_fp16_new.safetensors", TAGGER_NAME]


def files_to_upload():
    """{path in the repo: local file}; stops when a model is missing."""
    found = {pattern: [p for p in MODELS.glob(pattern) if p.is_file()] for pattern in FILES}
    tagger = next((MODELS / name for name in TAGGER_FILES if (MODELS / name).is_file()), None)
    missing = [pattern for pattern, paths in found.items() if not paths] + ([] if tagger else [TAGGER_NAME])
    if missing:
        raise SystemExit(f"missing in {MODELS}: {missing}")
    uploads = {p.relative_to(MODELS).as_posix(): p for paths in found.values() for p in paths}
    return {**uploads, TAGGER_NAME: tagger}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="user/name of the private model repo")
    args = ap.parse_args()
    uploads = files_to_upload()
    for name, path in uploads.items():
        print(f"{path.relative_to(MODELS).as_posix()} -> {name} ({path.stat().st_size / 1e6:.0f} MB)")
    api = HfApi()
    api.create_repo(args.repo, repo_type="model", private=True, exist_ok=True)
    if not api.repo_info(args.repo, repo_type="model").private:
        raise SystemExit(f"{args.repo} exists and is PUBLIC; make it private first (Manga109 license).")
    api.create_commit(
        repo_id=args.repo, repo_type="model", commit_message="Backend models for the Space",
        operations=[CommitOperationAdd(path_in_repo=name, path_or_fileobj=str(path)) for name, path in uploads.items()])
    print("uploaded to", f"https://huggingface.co/{args.repo}", "(private)")


if __name__ == "__main__":
    main()
