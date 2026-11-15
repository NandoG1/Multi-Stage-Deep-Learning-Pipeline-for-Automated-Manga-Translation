"""Manga element detection with the fine-tuned YOLO model.

Classes: face, body, text, frame (panel) and onomatopoeia. Ultralytics runs
the model on the GPU when PyTorch can see one, otherwise on the CPU.
"""
import os
from pathlib import Path
from threading import Lock

MODEL_PATH = Path(os.getenv("YOLO_MODEL_PATH", Path(__file__).resolve().parents[2] / "models" / "best.pt"))
IMAGE_SIZE = 1024
CONFIDENCE = 0.25
BATCH_SIZE = 4

_model = None
_load_lock = Lock()
_infer_lock = Lock()


def load_model():
    """Load the YOLO model once per process."""
    global _model
    with _load_lock:
        if _model is None:
            if not MODEL_PATH.is_file():
                raise FileNotFoundError(f"YOLO model not found at {MODEL_PATH}")
            from ultralytics import YOLO

            _model = YOLO(str(MODEL_PATH))
        return _model


def detect(images, batch_size=BATCH_SIZE):
    """Detections per image: [{"label", "confidence", "bbox": [x0, y0, x1, y1] in image pixels}]."""
    model = load_model()
    detections = []
    with _infer_lock:
        for start in range(0, len(images), batch_size):
            results = model.predict(
                images[start:start + batch_size],
                imgsz=IMAGE_SIZE,
                conf=CONFIDENCE,
                verbose=False,
            )
            for result in results:
                boxes = result.boxes
                detections.append([
                    {
                        "label": result.names[int(class_id)],
                        "confidence": round(confidence, 3),
                        "bbox": xyxy,
                    }
                    for xyxy, class_id, confidence in zip(
                        boxes.xyxy.tolist(),
                        boxes.cls.tolist(),
                        boxes.conf.tolist(),
                    )
                ])
    return detections
