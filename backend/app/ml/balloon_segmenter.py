"""Speech-balloon segmentation for typesetting.

Model: koharu YOLO26s-seg (Hugging Face mayocream/koharu-yolo26s), fine-tuned from
ShadowB/Manga109-panel-balloon-text-yolov26-segmentation on the MangaSeg annotations of Manga109
(classes frame, dialogue_text, balloon, onomatopoeia_text). Only the balloon masks are used: they give
the typesetter the real balloon shape, also for cloud-shaped, spiky and open balloons and for
balloons cut by a panel border, where the flood fill on the cleaned page fails.

The weights are loaded from the architecture yaml + safetensors (no pickle). Without the model files
the typesetter falls back to the flood-fill search (segment_balloons returns None).
"""
import json
import os
from pathlib import Path
from threading import Lock

import numpy as np

MODEL_DIR = Path(os.getenv("BALLOON_MODEL_DIR", Path(__file__).resolve().parents[2] / "models" / "balloon_seg"))
IMAGE_SIZE = 1280
CONFIDENCE = 0.25
BALLOON_CLASS = "balloon"

_model = None
_load_lock = Lock()
_infer_lock = Lock()


def available() -> bool:
    return all((MODEL_DIR / name).is_file() for name in ("model.safetensors", "yolo26s-seg.yaml", "config.json"))


def load_model():
    """Load the segmentation model once per process."""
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
    image = np.ascontiguousarray(np.repeat(gray[:, :, None], 3, axis=2))
    with _infer_lock:
        result = model.predict(image, imgsz=IMAGE_SIZE, conf=CONFIDENCE, retina_masks=True, verbose=False)[0]
    if result.masks is None:
        return []
    names = result.names
    masks = result.masks.data.cpu().numpy() > 0.5
    classes = result.boxes.cls.cpu().numpy().astype(int)
    return [mask for mask, class_id in zip(masks, classes) if names[class_id] == BALLOON_CLASS]
