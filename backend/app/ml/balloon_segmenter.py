import json
import logging
import os
from pathlib import Path
from threading import Lock

import numpy as np

from app.ml.manga_pdf import open_pdf, render_page_gray

logger = logging.getLogger(__name__)

MODEL_DIR = Path(os.getenv("BALLOON_MODEL_DIR", Path(__file__).resolve().parents[2] / "models" / "balloon_seg"))
IMAGE_SIZE = 1280
CONFIDENCE = 0.25
BALLOON_CLASS = "balloon"
SEGMENT_BALLOONS = True

_model = None
_load_lock = Lock()
_infer_lock = Lock()


def available() -> bool:
    return all((MODEL_DIR / name).is_file() for name in ("model.safetensors", "yolo26s-seg.yaml", "config.json"))


def load_model():
    global _model
    with _load_lock:
        if _model is None:
            if not available():
                raise FileNotFoundError(f"Balloon segmentation model not found in {MODEL_DIR}")
            from safetensors.torch import load_file
            from ultralytics import YOLO

            config = json.loads((MODEL_DIR / "config.json").read_text(encoding="utf-8"))
            model = YOLO(str(MODEL_DIR / "yolo26s-seg.yaml"), task="segment")
            model.model.load_state_dict(load_file(str(MODEL_DIR / "model.safetensors")), strict=True)
            model.model.names = {int(key): value for key, value in config["names"].items()}
            _model = model
        return _model


def segment_balloons(gray: np.ndarray) -> list[np.ndarray]:
    """Balloon masks (bool, same size as `gray`) of one page image."""
    model = load_model()
    balloon_ids = [class_id for class_id, name in model.model.names.items() if name == BALLOON_CLASS]
    image = np.ascontiguousarray(np.repeat(gray[:, :, None], 3, axis=2))
    with _infer_lock:
        result = model.predict(image, imgsz=IMAGE_SIZE, conf=CONFIDENCE, retina_masks=True, classes=balloon_ids,
                               verbose=False)[0]
    if result.masks is None:
        return []
    return list(result.masks.data.cpu().numpy() > 0.5)


def segment_page_balloons(pdf_bytes, cleaned):
    """Balloon masks of every page to typeset, found on the original page at the inpainting scale.

    Returns None when switched off or without the model files; the typesetter then uses flood fill.
    """
    if not SEGMENT_BALLOONS or not any(entry is not None for entry in cleaned):
        return None
    if not available():
        logger.warning("Balloon segmentation model not found in %s; typesetting uses flood fill.", MODEL_DIR)
        return None
    with open_pdf(pdf_bytes) as source:
        return [
            None if entry is None else segment_balloons(render_page_gray(page, entry[0]))
            for page, entry in zip(source, cleaned)
        ]
