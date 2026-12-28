import json
import os
from pathlib import Path
from threading import Lock

import numpy as np
import torch
from PIL import Image
from scipy.cluster.hierarchy import fcluster, linkage
from torch import nn

from app.ml.manga_pdf import model_scale, open_pdf, render_page_gray, scale_box

MODEL_DIR = Path(os.getenv(
    "IDENTITY_MODEL_DIR",
    Path(__file__).resolve().parents[2] / "models" / "identity",
))

FACE_MARGIN = 0.15
HEAD_FRACTION = 0.4
MAX_SIDE = 160
BATCH_SIZE = 64

_model = None
_load_lock = Lock()
_infer_lock = Lock()


class Embedder(nn.Module):
    """Backbone + projection head + L2 norm, as in character.ipynb (strict state-dict match)."""

    def __init__(self, backbone, dim):
        super().__init__()
        import timm
        self.backbone = timm.create_model(backbone, pretrained=False, num_classes=0)
        with torch.no_grad():
            self.backbone.eval()
            feat_dim = self.backbone(torch.zeros(1, 3, 64, 64)).shape[-1]
        self.head = (nn.Sequential(nn.Linear(feat_dim, 512), nn.BatchNorm1d(512), nn.ReLU(inplace=True),
                                   nn.Linear(512, dim)) if dim else nn.Identity())

    def forward(self, x):
        return nn.functional.normalize(self.head(self.backbone(x)), dim=-1)


def load_model():
    global _model
    with _load_lock:
        if _model is None:
            config_path, weights_path = MODEL_DIR / "config.json", MODEL_DIR / "embedder.pt"
            if not config_path.is_file() or not weights_path.is_file():
                raise FileNotFoundError(f"Identity model not found in {MODEL_DIR}")
            config = json.loads(config_path.read_text(encoding="utf-8"))
            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            net = Embedder(config["backbone"], config["dim"])
            net.load_state_dict(torch.load(weights_path, map_location="cpu", weights_only=True))
            _model = {
                "net": net.to(device).eval(),
                "device": device,
                "size": int(config.get("size", 128)),
                "threshold": float(config["threshold"]),
            }
        return _model


def _shrink(crop):
    if max(crop.size) > MAX_SIDE:
        factor = MAX_SIDE / max(crop.size)
        crop = crop.resize((max(1, int(crop.width * factor)), max(1, int(crop.height * factor))), Image.BILINEAR)
    return crop


def face_crop(gray_page, box):
    """Face box (page pixels) grown by FACE_MARGIN of its longer side, clamped to the page."""
    x0, y0, x1, y1 = box
    margin = FACE_MARGIN * max(x1 - x0, y1 - y0)
    return _shrink(gray_page.crop((
        max(0, int(x0 - margin)), max(0, int(y0 - margin)),
        min(gray_page.width, int(x1 + margin)), min(gray_page.height, int(y1 + margin)),
    )))


def head_crop(gray_page, box):
    """Top HEAD_FRACTION of a body box (page pixels), used when no face was detected."""
    x0, y0, x1, y1 = box
    return _shrink(gray_page.crop((
        max(0, int(x0)), max(0, int(y0)),
        min(gray_page.width, int(x1)), min(gray_page.height, int(y0 + HEAD_FRACTION * (y1 - y0))),
    )))


def _to_tensor(crop, size):
    crop = crop.convert("L")
    side = max(crop.size)
    canvas = Image.new("L", (side, side), 255)
    canvas.paste(crop, ((side - crop.width) // 2, (side - crop.height) // 2))
    x = torch.from_numpy(np.asarray(canvas.resize((size, size), Image.BILINEAR), dtype=np.float32) / 255.0)
    return ((x - 0.5) / 0.5)[None].repeat(3, 1, 1)


@torch.inference_mode()
def embed(crops):
    """L2-normalised embeddings, shape (len(crops), 128)."""
    model = load_model()
    net, device, size = model["net"], model["device"], model["size"]
    chunks = []
    with _infer_lock:
        for start in range(0, len(crops), BATCH_SIZE):
            x = torch.stack([_to_tensor(crop, size) for crop in crops[start:start + BATCH_SIZE]]).to(device)
            chunks.append(net(x).float().cpu().numpy())
    return np.concatenate(chunks) if chunks else np.zeros((0, 1), np.float32)


def assign_identities(crops, threshold=None):
    """One person index per crop, numbered by first appearance; crops of the same person share it."""
    if not crops:
        return []
    if len(crops) == 1:
        return [0]
    threshold = load_model()["threshold"] if threshold is None else threshold
    clusters = fcluster(linkage(embed(crops), method="average", metric="cosine"), t=threshold, criterion="distance")
    first = {}
    return [first.setdefault(cluster, len(first)) for cluster in clusters]


def identify_characters(pdf_bytes, pages):
    """Fill `identity` of every character: one "person-N" per person across all pages of the upload."""
    crops, owners = [], []
    with open_pdf(pdf_bytes) as document:
        for page, layout in zip(document, pages):
            if not layout["characters"]:
                continue
            scale = model_scale(page)
            gray = Image.fromarray(render_page_gray(page, scale))
            faces = {face["id"]: face for face in layout["faces"]}
            for character in layout["characters"]:
                face = faces.get(character["face_id"]) or (character if character["source"] == "face" else None)
                if face:
                    crops.append(face_crop(gray, scale_box(face["bbox"], scale)))
                    character["identity_crop"] = "face"
                else:
                    crops.append(head_crop(gray, scale_box(character["bbox"], scale)))
                    character["identity_crop"] = "head"
                owners.append(character)
    for character, person in zip(owners, assign_identities(crops)):
        character["identity"] = f"person-{person}"
    return pages
