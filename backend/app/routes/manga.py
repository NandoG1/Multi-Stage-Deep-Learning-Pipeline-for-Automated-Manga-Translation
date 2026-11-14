from io import BytesIO
from pathlib import Path
from threading import Lock

from sqlalchemy.orm import defer
import cv2
import numpy as np
import pymupdf
from PIL import Image
from flask import Blueprint, current_app, jsonify, request, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.core import db
from app.ml.inpainting_inference import boxes_to_mask, inpaint_page, load_inpainter
from app.ml.manga_ocr import read_page
from app.ml.panel_tagger import tag_page
from app.ml.translator import TranslationError, translate_record
from app.ml.typesetter import typeset_page
from app.ml.typography import analyze_text, harmonize_page
from app.models import Manga, MangaStatus

manga_bp = Blueprint('manga', __name__)

ALLOWED_TRANSLATE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'pdf'}
ALLOWED_UPLOAD_EXTENSIONS = {'png', 'jpg', 'jpeg', 'pdf'}
MAX_PAGE_COUNT = 100
MAX_COVER_EDGE = 400
MAX_READER_EDGE = 1800

# YOLO settings.
YOLO_IMAGE_SIZE = 1024
YOLO_CONFIDENCE = 0.25
YOLO_BATCH_SIZE = 4

# FOR CHECKING
DRAW_DETECTIONS = False
DETECTION_COLORS = {
    "body": (0.2, 0.5, 1.0),
    "face": (0.5, 0.2, 0.3),
    "text": (1.0, 0.1, 0.1),
    "frame": (0.1, 0.7, 0.2),
    "onomatopoeia": (1.0, 0.6, 0.0),
}

# GATv2 speaker-to-text settings.
# Pages are rendered at the Manga109 page height (1170 px) the model was
# trained on; the model input is then halved as in Gatv2.ipynb.
SPEAKER_RENDER_HEIGHT = 1170
SPEAKER_THRESHOLD = 0.5
SPEAKER_TOP_CANDIDATES = 3
# Distance post-processing from the notebook's inference cell.
SPEAKER_DISTANCE_PENALTY = True
# A face without a detected body (common in close-ups) becomes its own
# speaker candidate; otherwise its dialogue could never be attributed.
SPEAKER_FACE_AS_BODY = True

DRAW_SPEAKERS = False
SPEAKER_LINK_COLOR = (0.85, 0.0, 0.85)

# OCR was fine-tuned on text crops from Manga109 pages, so pages are
# rendered at the same 1170 px height before cropping.
OCR_RENDER_HEIGHT = 1170

# LaMa inpainting: generator weights from manga-lama.ipynb and the LaMa repo
# (github.com/advimman/lama at 786f5936) cloned into backend/third_party/lama.
INPAINT_WEIGHTS = Path(__file__).resolve().parents[2] / "models" / "generator_fp16.safetensors"
LAMA_REPO = Path(__file__).resolve().parents[2] / "third_party" / "lama"
# LaMa was fine-tuned on Manga109 pages, so pages are cleaned at that height.
INPAINT_RENDER_HEIGHT = 1170
# Onomatopoeia are not translated yet, so erasing them only damages the
# artwork (large hand-drawn SFX leave smeared holes). Enable together with SFX
# translation and typesetting.
INPAINT_ONOMATOPOEIA = False
# Furigana often sits just outside the YOLO text box (right of vertical
# columns, above horizontal lines). The erase box grows by this fraction of
# the character size on that side, and by TEXT_PAD on the others.
FURIGANA_PAD = 0.5
TEXT_PAD = 0.1
# Text in a bright balloon is erased stroke by stroke: only dark components
# that stay inside the erase box (glyphs, furigana). Balloon outlines, panel
# borders and sound effects cross the box edge and are kept, so LaMa does not
# have to redraw them. Text on artwork or dark backgrounds erases its box.
STROKE_INK = 160
STROKE_MIN_WHITE = 0.6

# Same-label YOLO boxes overlapping at least this much are one object.
DUPLICATE_IOU = 0.6

_yolo_model = None
_yolo_lock = Lock()
_speaker_model = None
_speaker_device = None
_speaker_lock = Lock()
_inpainter = None
_inpainter_lock = Lock()

def is_allowed_file(filename, allowed_set):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed_set


def prepare_manga_file(file_bytes, extension):
    try:
        source = pymupdf.open(stream=file_bytes, filetype=extension)
        if source.is_encrypted:
            source.close()
            raise ValueError("Password-protected PDFs are not supported.")

        if extension == "pdf":
            pdf_bytes = file_bytes
            document = source
        else:
            pdf_bytes = source.convert_to_pdf()
            source.close()
            document = pymupdf.open(stream=pdf_bytes, filetype="pdf")

        if document.page_count < 1:
            document.close()
            raise ValueError("The uploaded file does not contain any pages.")

        page = document.load_page(0)
        edge = max(page.rect.width, page.rect.height)
        scale = min(1, MAX_COVER_EDGE / edge) if edge > 0 else 1
        cover_bytes = page.get_pixmap(
            matrix=pymupdf.Matrix(scale, scale),
            alpha=False,
        ).tobytes("jpeg")
        page_count = document.page_count
        document.close()
        return pdf_bytes, cover_bytes, page_count
    except ValueError:
        raise
    except (pymupdf.FileDataError, RuntimeError) as error:
        raise ValueError(
            "Unable to process this file. Upload a valid PDF, PNG, or JPG."
        ) from error


def add_page_watermark(pdf_bytes):
    logo_path = Path(__file__).resolve().parent.parent / "assets" / "kai-logo.svg"
    logo_document = pymupdf.open(stream=logo_path.read_bytes(), filetype="svg")
    logo_pdf = pymupdf.open(stream=logo_document.convert_to_pdf(), filetype="pdf")
    logo_document.close()
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page in document:
            page_rect = page.rect
            size = min(page_rect.width, page_rect.height) * 0.14
            margin = min(page_rect.width, page_rect.height) * 0.035
            logo_rect = pymupdf.Rect(
                page_rect.x1 - size - margin,
                page_rect.y1 - size - margin,
                page_rect.x1 - margin,
                page_rect.y1 - margin,
            )
            page.show_pdf_page(
                logo_rect,
                logo_pdf,
                0,
                keep_proportion=True,
                overlay=True,
            )
        return document.tobytes(garbage=3, deflate=True)
    finally:
        document.close()
        logo_pdf.close()


def populate_legacy_manga_metadata(manga):
    if manga.cover_data and manga.page_count:
        return False

    try:
        pdf_bytes, cover_bytes, page_count = prepare_manga_file(
            manga.pdf_data,
            "pdf",
        )
    except ValueError as error:
        current_app.logger.warning(
            "Could not generate cover metadata for manga %s: %s",
            manga.id,
            error,
        )
        return False

    manga.pdf_data = pdf_bytes
    manga.cover_data = cover_bytes
    manga.page_count = page_count
    manga.file_size_bytes = len(pdf_bytes)
    return True


def run_yolo(images):
    """Load the model once, then run it. The lock keeps concurrent requests from sharing it at the same time."""
    global _yolo_model
    with _yolo_lock:
        if _yolo_model is None:
            model_path = Path(current_app.config["YOLO_MODEL_PATH"])
            if not model_path.is_file():
                raise FileNotFoundError(f"YOLO model not found at {model_path}")
            from ultralytics import YOLO
            _yolo_model = YOLO(str(model_path))
        return _yolo_model.predict(
            images,
            imgsz=YOLO_IMAGE_SIZE,
            conf=YOLO_CONFIDENCE,
            verbose=False,
        )


def detect_manga_pages(pdf_bytes):
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        detections = []
        for start in range(0, document.page_count, YOLO_BATCH_SIZE):
            stop = min(start + YOLO_BATCH_SIZE, document.page_count)
            images, scales = [], []
            for page in document.pages(start, stop):
                edge = max(page.rect.width, page.rect.height)
                scale = MAX_READER_EDGE / edge if edge > 0 else 1
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                images.append(Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples))
                scales.append(scale)

            for result, scale in zip(run_yolo(images), scales):
                boxes = result.boxes
                detections.append([
                    {
                        "label": result.names[int(class_id)],
                        "confidence": round(confidence, 3),
                        "bbox": [round(value / scale, 2) for value in xyxy],
                    }
                    for xyxy, class_id, confidence in zip(
                        boxes.xyxy.tolist(),
                        boxes.cls.tolist(),
                        boxes.conf.tolist(),
                    )
                ])
        return detections
    finally:
        document.close()


def draw_detections(pdf_bytes, detections):
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page, page_boxes in zip(document, detections):
            for box in page_boxes:
                color = DETECTION_COLORS.get(box["label"], (1.0, 0.0, 1.0))
                rect = pymupdf.Rect(box["bbox"])
                page.draw_rect(rect, color=color, width=1.5)
                page.insert_text(
                    (rect.x0 + 2, rect.y0 + 8),
                    f"{box['label']} {box['confidence']:.2f}",
                    fontsize=7,
                    color=color,
                )
        return document.tobytes(garbage=3, deflate=True)
    finally:
        document.close()


def find_container(bbox, candidate_boxes):
    """Index of the smallest candidate box containing the center of `bbox`, or -1."""
    cx = (bbox[0] + bbox[2]) / 2.0
    cy = (bbox[1] + bbox[3]) / 2.0
    best_index, best_area = -1, None
    for index, (x0, y0, x1, y1) in enumerate(candidate_boxes):
        if x0 <= cx <= x1 and y0 <= cy <= y1:
            area = (x1 - x0) * (y1 - y0)
            if best_area is None or area < best_area:
                best_index, best_area = index, area
    return best_index


def _group_overlapping(items, axis):
    """Group items whose spans on `axis` (0 = x, 1 = y) overlap by at least half of the shorter span."""
    groups = []
    for item in items:
        start, end = item["bbox"][axis], item["bbox"][axis + 2]
        for group in groups:
            overlap = min(end, group["end"]) - max(start, group["start"])
            if overlap >= 0.5 * min(end - start, group["end"] - group["start"]):
                group["items"].append(item)
                group["start"] = min(start, group["start"])
                group["end"] = max(end, group["end"])
                break
        else:
            groups.append({"start": start, "end": end, "items": [item]})
    return groups


def manga_reading_order(items):
    """Traditional manga order: rows top to bottom, columns right to left, then top to bottom."""
    rows = _group_overlapping(sorted(items, key=lambda item: item["bbox"][1]), axis=1)
    ordered = []
    for row in sorted(rows, key=lambda group: group["start"]):
        columns = _group_overlapping(
            sorted(row["items"], key=lambda item: -item["bbox"][2]),
            axis=0,
        )
        for column in sorted(columns, key=lambda group: -group["end"]):
            ordered.extend(sorted(column["items"], key=lambda item: item["bbox"][1]))
    return ordered


def page_reading_order(items, width, height):
    """Reading order over a whole page; a landscape page is a spread, read right page first."""
    if width <= height:
        return manga_reading_order(items)
    middle = width / 2
    right = [item for item in items if (item["bbox"][0] + item["bbox"][2]) / 2 >= middle]
    left = [item for item in items if (item["bbox"][0] + item["bbox"][2]) / 2 < middle]
    return manga_reading_order(right) + manga_reading_order(left)


def box_iou(a, b):
    inter_w = min(a[2], b[2]) - max(a[0], b[0])
    inter_h = min(a[3], b[3]) - max(a[1], b[1])
    if inter_w <= 0 or inter_h <= 0:
        return 0.0
    intersection = inter_w * inter_h
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - intersection
    return intersection / union if union > 0 else 0.0


def drop_duplicate_boxes(items):
    kept = []
    for item in sorted(items, key=lambda entry: -entry["confidence"]):
        if all(box_iou(item["bbox"], other["bbox"]) < DUPLICATE_IOU for other in kept):
            kept.append(item)
    return kept


def build_page_layout(page_number, width, height, page_boxes):
    """Turn one page of YOLO boxes into the structure shared by every later stage.

    All boxes are [x0, y0, x1, y1] in PDF points of that page. Lists are in
    reading order and IDs are page-local:

    {
        "page_number": 1, "width": 595.0, "height": 842.0,
        "panels":     [{"id": "panel-0", "order": 0, "bbox", "confidence"}],
        "texts":      [{"id": "text-0", "order": 0, "bbox", "confidence", "panel_id",
                        "ja": "OCR text" | None, "translation": "Indonesian text" | None,
                        "typography": {"orientation", "font_size", "stroke", "font_weight",
                                       "color", "background", "size_from_page"} | None,
                        "speaker": {"character_id", "probability"} | None,
                        "speaker_candidates": [{"character_id", "probability", "raw_probability"}]}],
        "characters": [{"id": "char-0", "bbox", "confidence", "panel_id", "face_id",
                        "source": "body" | "face"}],
        "faces":      [{"id": "face-0", "bbox", "confidence", "panel_id", "character_id"}],
        "onomatopoeia": [{"id": "sfx-0", "bbox", "confidence", "panel_id"}],
    }
    """
    def entries(label):
        return drop_duplicate_boxes([
            {"bbox": box["bbox"], "confidence": box["confidence"]}
            for box in page_boxes
            if box["label"] == label
        ])

    def with_ids(items, prefix):
        for index, item in enumerate(items):
            item["id"] = f"{prefix}-{index}"
        return items

    def page_order(items):
        return page_reading_order(items, width, height)

    panels = with_ids(page_order(entries("frame")), "panel")
    panel_boxes = [panel["bbox"] for panel in panels]

    def panel_id(bbox):
        index = find_container(bbox, panel_boxes)
        return panels[index]["id"] if index != -1 else None

    for order, panel in enumerate(panels):
        panel["order"] = order

    # Texts follow the panel order; texts outside every panel are placed
    # between panels by their own position.
    texts_by_panel = {}
    for text in entries("text"):
        text["panel_id"] = panel_id(text["bbox"])
        texts_by_panel.setdefault(text["panel_id"], []).append(text)
    reading_units = [
        {"bbox": panel["bbox"], "texts": texts_by_panel.get(panel["id"], [])}
        for panel in panels
    ] + [
        {"bbox": text["bbox"], "texts": [text]}
        for text in texts_by_panel.get(None, [])
    ]
    texts = []
    for unit in page_order(reading_units):
        texts.extend(manga_reading_order(unit["texts"]))
    with_ids(texts, "text")
    for order, text in enumerate(texts):
        text["order"] = order
        text["ja"] = None
        text["translation"] = None
        text["typography"] = None
        text["speaker"] = None
        text["speaker_candidates"] = []

    bodies = entries("body")
    for body in bodies:
        body["source"] = "body"
    faces = page_order(entries("face"))
    body_boxes = [body["bbox"] for body in bodies]
    face_owners = []
    for face in faces:
        owner = find_container(face["bbox"], body_boxes)
        if owner == -1 and SPEAKER_FACE_AS_BODY:
            bodies.append({
                "bbox": face["bbox"],
                "confidence": face["confidence"],
                "source": "face",
            })
            owner = len(bodies) - 1
        face_owners.append(bodies[owner] if owner != -1 else None)

    characters = with_ids(page_order(bodies), "char")
    for character in characters:
        character["panel_id"] = panel_id(character["bbox"])
        character["face_id"] = None

    with_ids(faces, "face")
    for face, owner in zip(faces, face_owners):
        face["panel_id"] = panel_id(face["bbox"])
        face["character_id"] = owner["id"] if owner else None
        if owner and owner["face_id"] is None:
            owner["face_id"] = face["id"]

    onomatopoeia = with_ids(page_order(entries("onomatopoeia")), "sfx")
    for effect in onomatopoeia:
        effect["panel_id"] = panel_id(effect["bbox"])

    return {
        "page_number": page_number,
        "width": round(width, 2),
        "height": round(height, 2),
        "panels": panels,
        "texts": texts,
        "characters": characters,
        "faces": faces,
        "onomatopoeia": onomatopoeia,
    }


def build_page_layouts(pdf_bytes, detections):
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        return [
            build_page_layout(index + 1, page.rect.width, page.rect.height, page_boxes)
            for index, (page, page_boxes) in enumerate(zip(document, detections))
        ]
    finally:
        document.close()


def run_speaker_model(image, **graph_inputs):
    """Load GATv2 once and score every text-character edge of one page.

    Returns (edge_index, raw_probabilities, probabilities) as CPU tensors.
    """
    global _speaker_model, _speaker_device
    from app.ml.gatv2 import (
        SPEAKER_EDGE,
        build_speaker_graph,
        load_speaker_model,
        score_speaker_edges,
    )

    graph = build_speaker_graph(**graph_inputs)
    with _speaker_lock:
        if _speaker_model is None:
            model_path = Path(current_app.config["GATV2_MODEL_PATH"])
            if not model_path.is_file():
                raise FileNotFoundError(f"GATv2 model not found at {model_path}")
            import torch
            _speaker_device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            _speaker_model = load_speaker_model(model_path, _speaker_device)
        raw_probabilities, probabilities = score_speaker_edges(
            _speaker_model,
            graph,
            image,
            _speaker_device,
            distance_penalty=SPEAKER_DISTANCE_PENALTY,
        )
    return graph[SPEAKER_EDGE].edge_index, raw_probabilities, probabilities


def attribute_speakers(pdf_bytes, pages):
    """Fill `speaker` and `speaker_candidates` of every text in `pages` using GATv2."""
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page, layout in zip(document, pages):
            texts, characters = layout["texts"], layout["characters"]
            if not texts or not characters or page.rect.height <= 0:
                continue

            scale = SPEAKER_RENDER_HEIGHT / page.rect.height
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)

            panel_indexes = {panel["id"]: index for index, panel in enumerate(layout["panels"])}
            character_indexes = {
                character["id"]: index for index, character in enumerate(characters)
            }
            faces = layout["faces"]

            def pixels(items):
                return [[value * scale for value in item["bbox"]] for item in items]

            def panel_indexes_of(items):
                return [panel_indexes.get(item["panel_id"], -1) for item in items]

            edge_index, raw_probabilities, probabilities = run_speaker_model(
                image,
                text_boxes=pixels(texts),
                face_boxes=pixels(faces),
                body_boxes=pixels(characters),
                panel_boxes=pixels(layout["panels"]),
                text_panels=panel_indexes_of(texts),
                face_panels=panel_indexes_of(faces),
                body_panels=panel_indexes_of(characters),
                face_bodies=[
                    character_indexes.get(face["character_id"], -1) for face in faces
                ],
                page_w=pixmap.width,
                page_h=pixmap.height,
            )

            candidates = [[] for _ in texts]
            for (text_index, character_index), raw, probability in zip(
                edge_index.t().tolist(),
                raw_probabilities.tolist(),
                probabilities.tolist(),
            ):
                candidates[text_index].append((probability, raw, characters[character_index]["id"]))

            for text, text_candidates in zip(texts, candidates):
                text_candidates.sort(reverse=True)
                text["speaker_candidates"] = [
                    {
                        "character_id": character_id,
                        "probability": round(probability, 4),
                        "raw_probability": round(raw, 4),
                    }
                    for probability, raw, character_id in text_candidates[:SPEAKER_TOP_CANDIDATES]
                ]
                # Abstain when even the best candidate is below the threshold.
                if text_candidates and text_candidates[0][0] >= SPEAKER_THRESHOLD:
                    best = text["speaker_candidates"][0]
                    text["speaker"] = {
                        "character_id": best["character_id"],
                        "probability": best["probability"],
                    }
        return pages
    finally:
        document.close()


def read_page_texts(pdf_bytes, pages):
    """Fill `ja` of every text in `pages` with the OCR result."""
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page, layout in zip(document, pages):
            texts = layout["texts"]
            if not texts or page.rect.height <= 0:
                continue
            scale = OCR_RENDER_HEIGHT / page.rect.height
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            boxes = [[value * scale for value in text["bbox"]] for text in texts]
            for text, ja in zip(texts, read_page(image, boxes)):
                text["ja"] = ja
        return pages
    finally:
        document.close()


def _render_gray(page, scale):
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY, alpha=False)
    gray = np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.stride)[:, :pixmap.width]
    return np.ascontiguousarray(gray)


def analyze_page_typography(pdf_bytes, pages):
    """Fill `typography` of every text from the original Japanese text (Canny + OpenCV)."""
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page, layout in zip(document, pages):
            texts = layout["texts"]
            if not texts or page.rect.height <= 0:
                continue
            scale = OCR_RENDER_HEIGHT / page.rect.height
            gray = _render_gray(page, scale)
            results = harmonize_page([
                analyze_text(gray, [value * scale for value in text["bbox"]], text["ja"]) for text in texts
            ])
            for text, result in zip(texts, results):
                if result:
                    result["font_size"] = round(result["font_size"] / scale, 2)
                    result["stroke"] = round(result["stroke"] / scale, 2)
                text["typography"] = result
        return pages
    finally:
        document.close()


def tag_page_panels(pdf_bytes, pages):
    """Add the WD tagger's `tags` to every panel in `pages`."""
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page, layout in zip(document, pages):
            panels = layout["panels"]
            edge = max(page.rect.width, page.rect.height)
            if not panels or edge <= 0:
                continue
            scale = MAX_READER_EDGE / edge
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            boxes = [[value * scale for value in panel["bbox"]] for panel in panels]
            for panel, tags in zip(panels, tag_page(image, boxes)):
                panel["tags"] = tags
        return pages
    finally:
        document.close()


def _speaker_letter(index):
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return letters[index % 26] * (index // 26 + 1)


def build_llm_pages(pages):
    """Combine every stage's output into the page records the translation LLM was trained on.

    Same shape as llm/format.py in the research pipeline:
    {"page_id": "page_001", "page": 1,
     "panels": {"p1": {"tags": [...]}},
     "characters": {"A": {}},
     "lines": [{"id": "t01", "src_id": "text-0", "panel": "p1", "speaker": "A", "ja": "..."}]}

    `src_id` points back to the item in `pages` so translations can be placed
    on the page again. Texts without OCR output are left out, as in the
    research pipeline. Speaker letters are page-local until the identity
    stage links characters across pages.
    """
    records = []
    for page in pages:
        panel_labels = {panel["id"]: f"p{panel['order'] + 1}" for panel in page["panels"]}
        speaker_labels = {}
        lines = []
        for text in page["texts"]:
            if not text["ja"]:
                continue
            speaker = text["speaker"]
            if speaker and speaker["character_id"] not in speaker_labels:
                speaker_labels[speaker["character_id"]] = _speaker_letter(len(speaker_labels))
            lines.append({
                "id": f"t{len(lines) + 1:02d}",
                "src_id": text["id"],
                "panel": panel_labels.get(text["panel_id"]),
                "speaker": speaker_labels[speaker["character_id"]] if speaker else None,
                "ja": text["ja"],
            })

        used_panels = {line["panel"] for line in lines}
        records.append({
            "page_id": f"page_{page['page_number']:03d}",
            "page": page["page_number"],
            "panels": {
                panel_labels[panel["id"]]: {"tags": panel.get("tags", [])}
                for panel in page["panels"]
                if panel_labels[panel["id"]] in used_panels
            },
            "characters": {label: {} for label in speaker_labels.values()},
            "lines": lines,
        })
    return records


def translate_pages(pages, llm_pages):
    """Fill `translation` of every text in `pages` from the LLM.

    A page whose translation fails keeps its Japanese text (untranslated
    texts are not erased) instead of failing the whole request; once the
    API's daily quota is used up the remaining pages are not tried.
    Returns (format-failure count, page numbers left untranslated). Raises
    when no page with text could be translated.
    """
    format_fail, failed, error = 0, [], None
    for page, record in zip(pages, llm_pages):
        if not record["lines"]:
            continue
        if error is not None and getattr(error, "daily_quota", False):
            failed.append(page["page_number"])
            continue
        try:
            translations, info = translate_record(record)
        except (OSError, TranslationError) as page_error:
            current_app.logger.warning("Page %s was not translated: %s", page["page_number"], page_error)
            error = page_error
            failed.append(page["page_number"])
            continue
        format_fail += info["format_fail"]
        by_source = {line["src_id"]: translations.get(line["id"], "") for line in record["lines"]}
        for text in page["texts"]:
            text["translation"] = by_source.get(text["id"])
    if error is not None and len(failed) == sum(1 for record in llm_pages if record["lines"]):
        raise error
    return format_fail, failed


def get_inpainter():
    """Load LaMa once per process, on the first request that needs it."""
    global _inpainter
    with _inpainter_lock:
        if _inpainter is None:
            if not INPAINT_WEIGHTS.is_file() or not (LAMA_REPO / "saicinpainting").is_dir():
                raise FileNotFoundError(f"LaMa weights or repo missing: {INPAINT_WEIGHTS}, {LAMA_REPO}")
            _inpainter = load_inpainter(INPAINT_WEIGHTS, LAMA_REPO)
        return _inpainter


def _erase_box(item, scale):
    """Box to erase in page pixels, grown towards the furigana side of the text."""
    x0, y0, x1, y1 = [value * scale for value in item["bbox"]]
    typography = item.get("typography")
    if not typography:
        return [x0, y0, x1, y1]
    size = typography["font_size"] * scale
    near, far = TEXT_PAD * size, FURIGANA_PAD * size
    if typography["orientation"] == "vertical":
        return [x0 - near, y0 - near, x1 + far, y1 + near]
    return [x0 - near, y0 - far, x1 + near, y1 + near]


def _stroke_mask(gray, box, text_box, typography):
    """Glyph pixels of a text in a bright balloon, or None to erase the whole box.

    Falls back to the box when the kept components miss part of the ink of
    the text box itself (a glyph touching the balloon outline).
    """
    height, width = gray.shape
    x0, y0 = max(0, int(box[0])), max(0, int(box[1]))
    x1, y1 = min(width, int(np.ceil(box[2]))), min(height, int(np.ceil(box[3])))
    if not typography or x1 <= x0 or y1 <= y0 or typography["background"] < 200:
        return None
    if (gray[y0:y1, x0:x1] >= 200).mean() < STROKE_MIN_WHITE:
        return None
    margin = max(8, int(0.5 * typography["font_size"]))
    wx0, wy0 = max(0, x0 - margin), max(0, y0 - margin)
    wx1, wy1 = min(width, x1 + margin), min(height, y1 + margin)
    ink = (gray[wy0:wy1, wx0:wx1] < STROKE_INK).astype(np.uint8)
    count, labels, stats, centroids = cv2.connectedComponentsWithStats(ink, connectivity=8)
    inside = np.zeros(ink.shape, bool)
    inside[y0 - wy0:y1 - wy0, x0 - wx0:x1 - wx0] = True
    border = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    keep = np.bincount(labels[inside], minlength=count) >= 0.6 * np.bincount(labels.ravel(), minlength=count)
    # small marks centred in the box (dakuten, furigana) even if they stick out
    small = stats[:, cv2.CC_STAT_AREA] <= (0.35 * typography["font_size"]) ** 2
    cx, cy = centroids[:, 0] + wx0, centroids[:, 1] + wy0
    keep |= small & (cx >= x0) & (cx < x1) & (cy >= y0) & (cy < y1)
    keep[0] = False
    keep[border] = False
    kept = keep[labels]
    tx0, ty0 = max(0, int(text_box[0]) - wx0), max(0, int(text_box[1]) - wy0)
    tx1, ty1 = int(np.ceil(text_box[2])) - wx0, int(np.ceil(text_box[3])) - wy0
    if kept[ty0:ty1, tx0:tx1].sum() < 0.8 * ink[ty0:ty1, tx0:tx1].sum():
        return None
    mask = np.zeros(gray.shape, bool)
    mask[wy0:wy1, wx0:wx1] = kept
    return mask


def inpaint_pages(pdf_bytes, pages):
    """Erase every translated text box (and onomatopoeia if enabled) with LaMa.

    Texts without a translation keep their Japanese original instead of
    becoming blank. Returns one (scale, cleaned grayscale page) per page, or
    None for pages with nothing to erase, which are kept as they are.
    """
    source = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        cleaned = []
        for page, layout in zip(source, pages):
            items = [text for text in layout["texts"] if text["translation"]]
            if INPAINT_ONOMATOPOEIA:
                items += layout["onomatopoeia"]
            if not items or page.rect.height <= 0:
                cleaned.append(None)
                continue
            scale = INPAINT_RENDER_HEIGHT / page.rect.height
            gray = _render_gray(page, scale)
            strokes = np.zeros(gray.shape, bool)
            boxes = []
            for item in items:
                box = _erase_box(item, scale)
                typography = item.get("typography")
                if typography:
                    typography = {**typography, "font_size": typography["font_size"] * scale}
                text_box = [value * scale for value in item["bbox"]]
                glyphs = _stroke_mask(gray, box, text_box, typography)
                if glyphs is None:
                    boxes.append(box)
                else:
                    strokes |= glyphs
            mask = boxes_to_mask(gray.shape[:2], boxes, polygons=None) | strokes
            cleaned.append((scale, inpaint_page(get_inpainter(), gray, mask)))
        return cleaned
    finally:
        source.close()


def typeset_pages(cleaned, pages):
    """Render every translation onto its cleaned page; returns the pages and a report per text."""
    results, report = [], []
    for entry, layout in zip(cleaned, pages):
        if entry is None:
            results.append(None)
            continue
        scale, gray = entry
        items = []
        for text in layout["texts"]:
            if not text["translation"]:
                continue
            typography = text["typography"]
            if typography:
                typography = {
                    **typography,
                    "font_size": typography["font_size"] * scale,
                    "stroke": typography["stroke"] * scale,
                }
            items.append({
                "id": text["id"],
                "bbox": [value * scale for value in text["bbox"]],
                "text": text["translation"],
                "typography": typography,
            })
        image, page_report = typeset_page(Image.fromarray(gray), items)
        results.append((scale, np.array(image)))
        report.extend(page_report)
    return results, report


def pages_to_pdf(pdf_bytes, rendered):
    """Replace every processed page with its image; other pages are copied unchanged."""
    source = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    output = pymupdf.open()
    try:
        for index, (page, entry) in enumerate(zip(source, rendered)):
            if entry is None:
                output.insert_pdf(source, from_page=index, to_page=index)
                continue
            buffer = BytesIO()
            Image.fromarray(entry[1]).save(buffer, format="JPEG", quality=92)
            new_page = output.new_page(width=page.rect.width, height=page.rect.height)
            new_page.insert_image(new_page.rect, stream=buffer.getvalue())
        return output.tobytes(garbage=3, deflate=True)
    finally:
        output.close()
        source.close()


def draw_speaker_links(pdf_bytes, pages):
    """Draw each text's reading order and a line to its predicted speaker."""
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page, layout in zip(document, pages):
            characters = {character["id"]: character for character in layout["characters"]}
            for text in layout["texts"]:
                x0, y0, x1, y1 = text["bbox"]
                page.insert_text(
                    (x0 + 2, y1 - 2),
                    f"#{text['order']}",
                    fontsize=8,
                    color=SPEAKER_LINK_COLOR,
                )
                speaker = text["speaker"]
                if speaker is None:
                    continue
                bx0, by0, bx1, by1 = characters[speaker["character_id"]]["bbox"]
                start = pymupdf.Point((x0 + x1) / 2, (y0 + y1) / 2)
                end = pymupdf.Point((bx0 + bx1) / 2, (by0 + by1) / 2)
                page.draw_line(start, end, color=SPEAKER_LINK_COLOR, width=1.5)
                page.draw_circle(end, 3, color=SPEAKER_LINK_COLOR, fill=SPEAKER_LINK_COLOR)
                page.insert_text(
                    (start.x + 3, start.y - 3),
                    f"{speaker['probability']:.2f}",
                    fontsize=7,
                    color=SPEAKER_LINK_COLOR,
                )
        return document.tobytes(garbage=3, deflate=True)
    finally:
        document.close()


@manga_bp.route('/translate', methods=['POST'])
def translate():
    files = request.files.getlist("files") or request.files.getlist("file")
    files = [file for file in files if file.filename]
    if not files:
        return jsonify({"error": "No file uploaded"}), 400

    invalid_files = [
        file.filename for file in files
        if not is_allowed_file(file.filename, ALLOWED_TRANSLATE_EXTENSIONS)
    ]
    if invalid_files:
        allowed_list = ", ".join(sorted(ALLOWED_TRANSLATE_EXTENSIONS))
        return jsonify({"error": f"Invalid file format. Allowed formats: {allowed_list}"}), 400

    extensions = [
        file.filename.rsplit(".", 1)[1].lower()
        for file in files
    ]
    pdf_count = extensions.count("pdf")
    if pdf_count and (pdf_count != 1 or len(files) != 1):
        return jsonify({
            "error": "Upload one PDF or multiple image files, not a combination."
        }), 400

    if not pdf_count and any(
        extension not in {"png", "jpg", "jpeg"} for extension in extensions
    ):
        return jsonify({"error": "Only PNG, JPG, and JPEG images can be combined."}), 400

    if pdf_count:
        try:
            pdf_bytes, _, _ = prepare_manga_file(files[0].read(), "pdf")
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
    else:
        combined_document = pymupdf.open()
        try:
            for file, extension in zip(files, extensions):
                image_pdf, _, _ = prepare_manga_file(file.read(), extension)
                source_document = pymupdf.open(
                    stream=image_pdf,
                    filetype="pdf",
                )
                try:
                    combined_document.insert_pdf(source_document)
                finally:
                    source_document.close()

            if combined_document.page_count < 1:
                return jsonify({
                    "error": "The uploaded images do not contain any pages."
                }), 400
            pdf_bytes = combined_document.tobytes(garbage=3, deflate=True)
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        except (pymupdf.FileDataError, RuntimeError):
            current_app.logger.exception("Could not compile uploaded manga images.")
            return jsonify({
                "error": "Unable to compile the uploaded manga images."
            }), 400
        finally:
            combined_document.close()

    # YOLO DETECTION
    try:
        detections = detect_manga_pages(pdf_bytes)
    except FileNotFoundError:
        current_app.logger.exception("YOLO model file is missing.")
        return jsonify({"error": "The detection model is not available on the server."}), 500
    current_app.logger.info(
        "YOLO found %s boxes on %s pages.",
        sum(len(page_boxes) for page_boxes in detections),
        len(detections),
    )

    # READING ORDER
    pages = build_page_layouts(pdf_bytes, detections)

    # OCR (fine-tuned manga-ocr, ONNX INT8)
    try:
        read_page_texts(pdf_bytes, pages)
    except FileNotFoundError:
        current_app.logger.exception("OCR model files are missing.")
        return jsonify({"error": "The OCR model is not available on the server."}), 500

    # TYPOGRAPHY ANALYSIS (Canny + OpenCV on the original Japanese text)
    analyze_page_typography(pdf_bytes, pages)

    # SPEAKER-TO-TEXT (GATv2)
    try:
        attribute_speakers(pdf_bytes, pages)
    except FileNotFoundError:
        current_app.logger.exception("GATv2 speaker model file is missing.")
        return jsonify({
            "error": "The speaker attribution model is not available on the server."
        }), 500
    current_app.logger.info(
        "GATv2 assigned speakers to %s of %s texts.",
        sum(1 for page in pages for text in page["texts"] if text["speaker"]),
        sum(len(page["texts"]) for page in pages),
    )

    # VISUAL CONTEXT (WD tagger on panels)
    try:
        tag_page_panels(pdf_bytes, pages)
    except FileNotFoundError:
        current_app.logger.exception("Tagger model file is missing.")
        return jsonify({"error": "The tagger model is not available on the server."}), 500

    # Next stages read and extend `pages` (structure: build_page_layout).
    # TODO: IDENTITY -> stable speaker letters across pages

    # All stage results combined into one record per page for the LLM.
    llm_pages = build_llm_pages(pages)

    # TRANSLATION (Qwen3.5)
    try:
        format_fail, untranslated_pages = translate_pages(pages, llm_pages)
    except (OSError, TranslationError) as error:
        current_app.logger.exception("Translation failed.")
        message = (
            "The translation API's daily quota is used up; try again later."
            if getattr(error, "daily_quota", False)
            else "The translation model is not available on the server."
        )
        return jsonify({"error": message}), 503 if getattr(error, "daily_quota", False) else 500
    current_app.logger.info(
        "Translated %s lines; %s needed the per-line fallback; pages left untranslated: %s.",
        sum(len(record["lines"]) for record in llm_pages),
        format_fail,
        untranslated_pages or "none",
    )

    if request.args.get("format") == "json":
        return jsonify({"pages": pages, "llm_pages": llm_pages, "untranslated_pages": untranslated_pages})

    # INPAINTING (LaMa): the rest of the pipeline continues on the cleaned pages
    try:
        cleaned = inpaint_pages(pdf_bytes, pages)
    except FileNotFoundError:
        current_app.logger.exception("LaMa inpainting model is missing.")
        return jsonify({"error": "The inpainting model is not available on the server."}), 500

    # TEXT RENDERING & AUTOMATED TYPESETTING
    rendered, typeset_report = typeset_pages(cleaned, pages)
    current_app.logger.info(
        "Typeset %s texts; %s fit inside their area.",
        len(typeset_report),
        sum(1 for item in typeset_report if item["fits"]),
    )
    pdf_bytes = pages_to_pdf(pdf_bytes, rendered)

    if DRAW_DETECTIONS:
        pdf_bytes = draw_detections(pdf_bytes, detections)
    if DRAW_SPEAKERS:
        pdf_bytes = draw_speaker_links(pdf_bytes, pages)

    try:
        pdf_bytes = add_page_watermark(pdf_bytes)
    except (pymupdf.FileDataError, RuntimeError):
        current_app.logger.exception("Could not watermark the compiled manga PDF.")
        return jsonify({"error": "Unable to prepare the manga preview."}), 500

    response = send_file(
        BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=False,
        download_name="manga-preview.pdf",
    )
    if untranslated_pages:
        response.headers["X-Untranslated-Pages"] = ",".join(map(str, untranslated_pages))
    return response


@manga_bp.route('/upload', methods=['POST'])
@jwt_required()
def upload():
    current_user_id = int(get_jwt_identity())

    files = request.files.getlist("files") or request.files.getlist("file")
    files = [file for file in files if file.filename]
    if not files:
        return jsonify({"error": "No file provided"}), 400

    title = request.form.get('title')
    status_input = request.form.get('status', MangaStatus.PLAN_TO_READ.value)

    if not title or not title.strip():
        return jsonify({"error": "Title is required"}), 400

    invalid_files = [
        file.filename for file in files
        if not is_allowed_file(file.filename, ALLOWED_UPLOAD_EXTENSIONS)
    ]
    if invalid_files:
        allowed_list = ", ".join(sorted(ALLOWED_UPLOAD_EXTENSIONS))
        return jsonify({"error": f"Invalid file format. Allowed formats: {allowed_list}"}), 400

    try:
        status_enum = MangaStatus(status_input)
    except ValueError:
        return jsonify({"error": f"Invalid status. Allowed values: {[e.value for e in MangaStatus]}"}), 400

    combined_document = pymupdf.open()
    try:
        for file in files:
            extension = file.filename.rsplit('.', 1)[1].lower()
            pdf_bytes, _, _ = prepare_manga_file(file.read(), extension)
            source_document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
            combined_document.insert_pdf(source_document)
            source_document.close()

        if combined_document.page_count < 1:
            return jsonify({"error": "The uploaded files do not contain any pages."}), 400

        combined_pdf = combined_document.tobytes(garbage=3, deflate=True)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except (pymupdf.FileDataError, RuntimeError) as error:
        current_app.logger.exception("Could not combine uploaded manga pages.")
        return jsonify({"error": "Unable to combine the uploaded manga files."}), 400
    finally:
        combined_document.close()

    try:
        pdf_bytes, cover_bytes, page_count = prepare_manga_file(combined_pdf, "pdf")
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    new_manga = Manga(
        user_id=current_user_id,
        title=title.strip(),
        pdf_data=pdf_bytes,
        cover_data=cover_bytes,
        page_count=page_count,
        file_size_bytes=len(pdf_bytes),
        status=status_enum
    )

    db.session.add(new_manga)
    db.session.commit()

    return jsonify({
        "message": "Manga saved to your library successfully.",
        "manga": new_manga.to_dict(include_cover=True)
    }), 201

@manga_bp.route('/list', methods=['GET'])
@jwt_required()
def list_manga():
    current_user_id = int(get_jwt_identity())

    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 10, type=int)
    status_filter = request.args.get('status', type=str)
    search = request.args.get('search', type=str)
    sort_by = request.args.get('sort_by', 'created_date', type=str)
    order = request.args.get('order', 'desc', type=str)

    if page < 1 or per_page < 1 or per_page > MAX_PAGE_COUNT:
        return jsonify({"error": f"Page must be positive and per_page must be between 1 and {MAX_PAGE_COUNT}."}), 400

    query = Manga.query.options(defer(Manga.pdf_data)).filter_by(user_id=current_user_id)

    if status_filter:
        try:
            valid_status = MangaStatus(status_filter)
            query = query.filter_by(status=valid_status)
        except ValueError:
            return jsonify({"error": f"Invalid status filter. Allowed values: {[e.value for e in MangaStatus]}"}), 400

    if search:
        query = query.filter(Manga.title.ilike(f"%{search}%"))

    ALLOWED_SORT_FIELDS = {
        'created_date': Manga.created_date,
        'last_updated_date': Manga.last_updated_date,
        'created_at': Manga.created_date,
        'updated_at': Manga.last_updated_date,
        'title': Manga.title,
        'id': Manga.id,
        'page_count': Manga.page_count,
    }

    if sort_by not in ALLOWED_SORT_FIELDS:
        return jsonify({"error": "Invalid sort field."}), 400
    if order.lower() not in {'asc', 'desc'}:
        return jsonify({"error": "Order must be either 'asc' or 'desc'."}), 400

    sort_column = ALLOWED_SORT_FIELDS[sort_by]

    if order.lower() == 'asc':
        query = query.order_by(sort_column.asc(), Manga.id.asc())
    else:
        query = query.order_by(sort_column.desc(), Manga.id.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    metadata_updated = False
    for manga in pagination.items:
        if populate_legacy_manga_metadata(manga):
            metadata_updated = True
    if metadata_updated:
        db.session.commit()

    return jsonify({
        "mangas": [manga.to_dict(include_cover=True) for manga in pagination.items],
        "pagination": {
            "total_items": pagination.total,
            "total_pages": pagination.pages,
            "current_page": pagination.page,
            "per_page": pagination.per_page,
            "has_next": pagination.has_next,
            "has_prev": pagination.has_prev
        }
    }), 200

@manga_bp.route('/get/<int:manga_id>', methods=['GET'])
@jwt_required()
def get_manga_file(manga_id):
    current_user_id = int(get_jwt_identity())
    manga = Manga.query.filter_by(id=manga_id, user_id=current_user_id).first()

    if not manga:
        return jsonify({"error": "Manga not found or unauthorized access"}), 404

    response = send_file(
        BytesIO(manga.pdf_data),
        mimetype="application/pdf",
        as_attachment=False,
        download_name=f"{manga.title}.pdf",
    )
    response.headers["Cache-Control"] = "private, no-store"
    return response


@manga_bp.route('/page/<int:manga_id>/<int:page_number>', methods=['GET'])
@jwt_required()
def get_manga_page(manga_id, page_number):
    current_user_id = int(get_jwt_identity())
    manga = Manga.query.filter_by(id=manga_id, user_id=current_user_id).first()

    if not manga:
        return jsonify({"error": "Manga not found or unauthorized access"}), 404
    if page_number < 1 or (manga.page_count and page_number > manga.page_count):
        return jsonify({"error": "Page number is outside this manga."}), 404

    try:
        document = pymupdf.open(stream=manga.pdf_data, filetype="pdf")
        if page_number > document.page_count:
            document.close()
            return jsonify({"error": "Page number is outside this manga."}), 404
        page = document.load_page(page_number - 1)
        edge = max(page.rect.width, page.rect.height)
        scale = min(2, MAX_READER_EDGE / edge) if edge > 0 else 1
        image_bytes = page.get_pixmap(
            matrix=pymupdf.Matrix(scale, scale),
            alpha=False,
        ).tobytes("jpeg")
        document.close()
    except (pymupdf.FileDataError, RuntimeError) as error:
        current_app.logger.exception("Could not render page %s of manga %s", page_number, manga_id)
        return jsonify({"error": "This manga page could not be rendered."}), 422

    response = send_file(
        BytesIO(image_bytes),
        mimetype="image/jpeg",
        download_name=f"manga-{manga_id}-page-{page_number}.jpg",
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Page-Number"] = str(page_number)
    return response


@manga_bp.route('/progress/<int:manga_id>', methods=['PUT'])
@jwt_required()
def update_read_progress(manga_id):
    current_user_id = int(get_jwt_identity())
    manga = Manga.query.filter_by(id=manga_id, user_id=current_user_id).first()

    if not manga:
        return jsonify({"error": "Manga not found or unauthorized access"}), 404

    data = request.get_json(silent=True)
    page_number = data.get("last_read_page") if isinstance(data, dict) else None
    if (
        not isinstance(page_number, int)
        or isinstance(page_number, bool)
        or page_number < 1
        or (manga.page_count and page_number > manga.page_count)
    ):
        return jsonify({"error": "last_read_page must be a valid page in this manga."}), 400

    manga.last_read_page = page_number
    manga.has_started_reading = True
    db.session.commit()
    return jsonify({
        "message": "Reading progress updated.",
        "last_read_page": manga.last_read_page,
        "has_started_reading": manga.has_started_reading,
    }), 200


@manga_bp.route('/delete/<int:manga_id>', methods=['DELETE'])
@jwt_required()
def delete(manga_id):
    current_user_id = int(get_jwt_identity())

    manga = Manga.query.filter_by(id=manga_id, user_id=current_user_id).first()

    if not manga:
        return jsonify({"error": "Manga not found or unauthorized access"}), 404

    db.session.delete(manga)
    db.session.commit()

    return jsonify({"message": f"Manga ID {manga_id} deleted successfully."}), 200

@manga_bp.route('/edit/<int:manga_id>', methods=['PUT'])
@jwt_required()
def edit(manga_id):
    current_user_id = int(get_jwt_identity())
    data = request.form.to_dict() if request.mimetype == "multipart/form-data" else (request.get_json(silent=True) or {})

    manga = Manga.query.filter_by(id=manga_id, user_id=current_user_id).first()

    if not manga:
        return jsonify({"error": "Manga not found or unauthorized access"}), 404

    if 'title' in data:
        if not isinstance(data['title'], str) or not data['title'].strip():
            return jsonify({"error": "Title cannot be empty"}), 400
        manga.title = data['title'].strip()

    if 'status' in data:
        try:
            manga.status = MangaStatus(data['status'])
        except ValueError:
            return jsonify({
                "error": f"Invalid status. Allowed values are: {[e.value for e in MangaStatus]}"
            }), 400

    cover_file = request.files.get("cover")
    if cover_file:
        if cover_file.filename == "" or not is_allowed_file(cover_file.filename, {"png", "jpg", "jpeg"}):
            return jsonify({"error": "Choose a PNG or JPG cover image."}), 400
        try:
            _, cover_bytes, _ = prepare_manga_file(
                cover_file.read(),
                cover_file.filename.rsplit(".", 1)[1].lower(),
            )
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        manga.cover_data = cover_bytes

    db.session.commit()

    return jsonify({
        "message": "Manga metadata updated successfully.",
        "manga": manga.to_dict(include_cover=True)
    }), 200