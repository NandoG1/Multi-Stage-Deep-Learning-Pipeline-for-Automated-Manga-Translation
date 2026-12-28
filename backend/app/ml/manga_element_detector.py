import os
from pathlib import Path
from threading import Lock

from app.ml.manga_pdf import open_pdf, reader_scale, render_page

MODEL_PATH = Path(os.getenv("YOLO_MODEL_PATH", Path(__file__).resolve().parents[2] / "models" / "best.pt"))
IMAGE_SIZE = 1024
CONFIDENCE = 0.25
BATCH_SIZE = 4

_model = None
_load_lock = Lock()
_infer_lock = Lock()


def load_model():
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


def detect_manga_pages(pdf_bytes):
    """YOLO boxes of every page, with bboxes in PDF points of that page."""
    with open_pdf(pdf_bytes) as document:
        detections = []
        for start in range(0, document.page_count, BATCH_SIZE):
            pages = list(document.pages(start, min(start + BATCH_SIZE, document.page_count)))
            scales = [reader_scale(page) for page in pages]
            images = [render_page(page, scale) for page, scale in zip(pages, scales)]
            for page_boxes, scale in zip(detect(images), scales):
                detections.append([
                    {**box, "bbox": [round(value / scale, 2) for value in box["bbox"]]}
                    for box in page_boxes
                ])
        return detections
