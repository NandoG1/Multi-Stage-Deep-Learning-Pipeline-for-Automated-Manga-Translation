import time
from collections import Counter
from io import BytesIO
from pathlib import Path

from sqlalchemy.orm import defer
import cv2
import numpy as np
import pymupdf
from PIL import Image
from flask import Blueprint, current_app, jsonify, request, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.core import db
from app.ml import balloon_segmenter
from app.ml.character_context import describe_characters
from app.ml.character_identity import assign_identities, face_crop, head_crop
from app.ml.gatv2 import predict_speakers
from app.ml.inpainting_inference import boxes_to_mask, get_inpainter, inpaint_page
from app.ml.manga_ocr import plausible_sound_effect, read_page
from app.ml.object_detection import BATCH_SIZE as DETECTION_BATCH_SIZE, detect
from app.ml.panel_tagger import offload as offload_tagger, tag_page
from app.ml.translator import SFX_SPEAKER, TranslationError, translate_record, uses_local_model
from app.ml.typesetter import typeset_page
from app.ml.typography import analyze_text, harmonize_page
from app.models import Manga, MangaStatus
from app.routes import manga_log

manga_bp = Blueprint('manga', __name__)

ALLOWED_TRANSLATE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'pdf'}
ALLOWED_UPLOAD_EXTENSIONS = {'png', 'jpg', 'jpeg', 'pdf'}
MAX_PAGE_COUNT = 100
MAX_COVER_EDGE = 400
MAX_READER_EDGE = 1800

# FOR CHECKING
# Log every stage's result per page and text (OCR text, speakers, tags, the
# LLM's JSON, ...); False logs only one summary line per stage.
LOG_STAGE_DETAILS = True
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

# Character identity (MobileNetV4) was trained on face crops from Manga109
# pages, so pages are rendered at the same 1170 px height before cropping.
IDENTITY_RENDER_HEIGHT = 1170

# OCR was fine-tuned on text crops from Manga109 pages, so pages are
# rendered at the same 1170 px height before cropping.
OCR_RENDER_HEIGHT = 1170

# LaMa was fine-tuned on Manga109 pages, so pages are cleaned at that height.
INPAINT_RENDER_HEIGHT = 1170
# Typesetting uses the balloon masks of a segmentation model (app/ml/balloon_segmenter.py,
# YOLO26s-seg on the original page at the inpainting scale) as the area of each dialogue text;
# without it (or without the model files) the balloon is searched by flood fill on the cleaned page.
SEGMENT_BALLOONS = True
# Only translated sound effects are erased and replaced by their caption: a
# caption drawn over the untouched original left fragments of it around the
# caption. Untranslated ones stay as drawn (erasing every SFX left smeared
# holes in the artwork where large ones crossed the drawing).
INPAINT_ONOMATOPOEIA = True

# Sound effects (onomatopoeia) are translated and typeset in a display font.
# Only short kana readings with a confidence of at least SFX_MIN_CONFIDENCE
# are translated; the others stay in Japanese. With the current OCR model, on
# 500 Manga109 sound effects (COO annotations) 88% of the readings pass and 95%
# of those are right (the earlier dialogue-only model: 44% passed, 72% right).
TRANSLATE_ONOMATOPOEIA = True
SFX_OCR_PAD = 0
SFX_MIN_CONFIDENCE = 0.8
# Below this YOLO confidence an "onomatopoeia" box is often dialogue or other
# writing (on 665 detections in 12 Manga109 titles: 53-73% real SFX under 0.5,
# 90-99% above). Translated SFX are 97.0% real at 0.5 versus 91.4% with every
# box, keeping 320 of the 352 real ones.
SFX_MIN_DETECTION = 0.5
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

_device_logged = False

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


def detect_manga_pages(pdf_bytes):
    """YOLO boxes of every page, with bboxes in PDF points of that page."""
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        detections = []
        for start in range(0, document.page_count, DETECTION_BATCH_SIZE):
            stop = min(start + DETECTION_BATCH_SIZE, document.page_count)
            images, scales = [], []
            for page in document.pages(start, stop):
                edge = max(page.rect.width, page.rect.height)
                scale = MAX_READER_EDGE / edge if edge > 0 else 1
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                images.append(Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples))
                scales.append(scale)

            for page_boxes, scale in zip(detect(images), scales):
                detections.append([
                    {**box, "bbox": [round(value / scale, 2) for value in box["bbox"]]}
                    for box in page_boxes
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
                        "source": "body" | "face",
                        "identity": "person-0" | None,   (same person across all pages of the upload)
                        "identity_crop": "face" | "head" | None,
                        "gender": "female" | "male" | None, "emotions": [...], "tags": [...]}],
        "faces":      [{"id": "face-0", "bbox", "confidence", "panel_id", "character_id"}],
        "onomatopoeia": [{"id": "sfx-0", "bbox", "confidence", "panel_id",
                          "ja": accepted OCR text | None, "ocr": {"text", "confidence"} | None,
                          "translation": "Indonesian sound effect" | None}],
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
        character["identity"] = None
        character["identity_crop"] = None
        character["gender"] = None
        character["emotions"] = []
        character["tags"] = []

    with_ids(faces, "face")
    for face, owner in zip(faces, face_owners):
        face["panel_id"] = panel_id(face["bbox"])
        face["character_id"] = owner["id"] if owner else None
        if owner and owner["face_id"] is None:
            owner["face_id"] = face["id"]

    onomatopoeia = with_ids(page_order(entries("onomatopoeia")), "sfx")
    for effect in onomatopoeia:
        effect["panel_id"] = panel_id(effect["bbox"])
        effect["ja"] = None
        effect["ocr"] = None
        effect["translation"] = None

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

            edge_index, raw_probabilities, probabilities = predict_speakers(
                image,
                distance_penalty=SPEAKER_DISTANCE_PENALTY,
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


def identify_characters(pdf_bytes, pages):
    """Fill `identity` of every character: one "person-N" per person across all pages of the upload.

    Each character is cropped as the identity model was trained (its face,
    or the top of its body when no face was detected); all crops of the
    upload are clustered together, so a person keeps one identity across
    panels and pages.
    """
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        crops, owners = [], []
        for page, layout in zip(document, pages):
            if not layout["characters"] or page.rect.height <= 0:
                continue
            scale = IDENTITY_RENDER_HEIGHT / page.rect.height
            gray = Image.fromarray(_render_gray(page, scale))
            faces = {face["id"]: face for face in layout["faces"]}
            for character in layout["characters"]:
                face = faces.get(character["face_id"])
                # a character made from a face alone has the face as its box
                face_box = face["bbox"] if face else character["bbox"] if character["source"] == "face" else None
                if face_box is not None:
                    crops.append(face_crop(gray, [value * scale for value in face_box]))
                    character["identity_crop"] = "face"
                else:
                    crops.append(head_crop(gray, [value * scale for value in character["bbox"]]))
                    character["identity_crop"] = "head"
                owners.append(character)
        for character, person in zip(owners, assign_identities(crops)):
            character["identity"] = f"person-{person}"
        return pages
    finally:
        document.close()


def read_page_texts(pdf_bytes, pages):
    """Fill `ja` of every text, and of the sound effects the OCR reads reliably."""
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page, layout in zip(document, pages):
            texts = layout["texts"]
            effects = [
                effect for effect in layout["onomatopoeia"]
                if TRANSLATE_ONOMATOPOEIA and effect["confidence"] >= SFX_MIN_DETECTION
            ]
            if not (texts or effects) or page.rect.height <= 0:
                continue
            scale = OCR_RENDER_HEIGHT / page.rect.height
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            boxes = [[value * scale for value in text["bbox"]] for text in texts]
            for text, ja in zip(texts, read_page(image, boxes)):
                text["ja"] = ja
            # sound effects: tight crop (no neighbouring dialogue), kept only when plausible and confident
            boxes = [[value * scale for value in effect["bbox"]] for effect in effects]
            for effect, (reading, confidence) in zip(
                effects, read_page(image, boxes, pad=SFX_OCR_PAD, with_confidence=True)
            ):
                effect["ocr"] = {"text": reading, "confidence": round(confidence, 3)}
                accepted = confidence >= SFX_MIN_CONFIDENCE and plausible_sound_effect(reading)
                effect["ja"] = reading if accepted else None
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


def describe_page_characters(pdf_bytes, pages):
    """Fill `gender`, `emotions` and `tags` of every character that speaks a text (tagger on face and body)."""
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page, layout in zip(document, pages):
            speakers = {text["speaker"]["character_id"] for text in layout["texts"] if text["speaker"]}
            characters = [character for character in layout["characters"] if character["id"] in speakers]
            edge = max(page.rect.width, page.rect.height)
            if not characters or edge <= 0:
                continue
            scale = MAX_READER_EDGE / edge
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            faces = {face["id"]: face for face in layout["faces"]}
            crops = []
            for character in characters:
                face = faces.get(character["face_id"])
                crops.append({
                    "face_box": [value * scale for value in face["bbox"]] if face else None,
                    # a character made from a face alone has no separate body
                    "body_box": ([value * scale for value in character["bbox"]]
                                 if character["source"] == "body" else None),
                })
            for character, context in zip(characters, describe_characters(image, crops)):
                character.update(context)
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
     "characters": {"A": {"gender": "female", "emotions": ["joy"]}},
     "lines": [{"id": "t01", "src_id": "text-0", "panel": "p1", "speaker": "A", "ja": "..."}]}

    `src_id` points back to the item in `pages` so translations can be placed
    on the page again. Texts without OCR output are left out, as in the
    research pipeline. Sound effects with an accepted reading come after the
    dialogue with the speaker SFX_SPEAKER.

    Speaker letters are shared by the whole upload, as in the research
    pipeline: one letter per person found by the identity stage (per
    character box when that stage did not run), lettered in the order the
    people first speak. A person's gender is the majority over all their
    described appearances in the upload; their emotions on a page combine
    that page's appearances ("neutral" only when nothing else was found).
    """
    def person(page, character):
        return character.get("identity") or f"page-{page['page_number']}:{character['id']}"

    letters, gender_votes = {}, {}
    for page in pages:
        characters = {character["id"]: character for character in page["characters"]}
        for text in page["texts"]:
            if text["ja"] and text["speaker"]:
                speaker = person(page, characters[text["speaker"]["character_id"]])
                letters.setdefault(speaker, _speaker_letter(len(letters)))
        for character in page["characters"]:
            if character["gender"]:
                gender_votes.setdefault(person(page, character), Counter())[character["gender"]] += 1
    genders = {speaker: votes.most_common(1)[0][0] for speaker, votes in gender_votes.items()}

    records = []
    for page in pages:
        characters = {character["id"]: character for character in page["characters"]}
        panel_labels = {panel["id"]: f"p{panel['order'] + 1}" for panel in page["panels"]}
        appearances = {}
        lines = []
        for text in page["texts"]:
            if not text["ja"]:
                continue
            letter = None
            if text["speaker"]:
                character = characters[text["speaker"]["character_id"]]
                letter = letters[person(page, character)]
                appearances.setdefault(letter, (person(page, character), []))[1].append(character)
            lines.append({
                "id": f"t{len(lines) + 1:02d}",
                "src_id": text["id"],
                "panel": panel_labels.get(text["panel_id"]),
                "speaker": letter,
                "ja": text["ja"],
            })
        # sound effects follow the dialogue, as in the research pipeline's translate_sfx
        for effect in page["onomatopoeia"]:
            if effect["ja"]:
                lines.append({
                    "id": f"t{len(lines) + 1:02d}",
                    "src_id": effect["id"],
                    "panel": panel_labels.get(effect["panel_id"]),
                    "speaker": SFX_SPEAKER,
                    "ja": effect["ja"],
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
            "characters": {
                letter: _person_context(genders.get(appearances[letter][0]), appearances[letter][1])
                for letter in sorted(appearances, key=lambda letter: (len(letter), letter))
            },
            "lines": lines,
        })
    return records


def _person_context(gender, appearances):
    """LLM character entry of one person on one page from the character boxes they speak from."""
    emotions = sorted({emotion for character in appearances for emotion in character["emotions"]})
    if len(emotions) > 1:
        emotions = [emotion for emotion in emotions if emotion != "neutral"]
    context = {}
    if gender:
        context["gender"] = gender
    if emotions:
        context["emotions"] = emotions
    return context


def translate_pages(pages, llm_pages):
    """Fill `translation` of every text in `pages` from the LLM.

    A page whose translation fails keeps its Japanese text (untranslated
    texts are not erased) instead of failing the whole request; once the
    API's daily quota is used up the remaining pages are not tried.
    Returns (format-failure count, page numbers left untranslated). Raises
    when no page with text could be translated.
    """
    format_fail, failed, error = 0, [], None
    if uses_local_model():
        # the tagger is done for this request; its VRAM goes to the LLM (4 GB card)
        offload_tagger()
    for page, record in zip(pages, llm_pages):
        if not record["lines"]:
            continue
        if error is not None and getattr(error, "daily_quota", False):
            failed.append(page["page_number"])
            continue
        started = time.perf_counter()
        try:
            translations, info = translate_record(record)
        except (OSError, TranslationError) as page_error:
            current_app.logger.warning("Page %s was not translated: %s", page["page_number"], page_error)
            error = page_error
            failed.append(page["page_number"])
            continue
        if LOG_STAGE_DETAILS:
            current_app.logger.info("\n".join(manga_log.translation_lines(
                record, translations, info["format_fail"], time.perf_counter() - started)))
        format_fail += info["format_fail"]
        by_source = {line["src_id"]: translations.get(line["id"], "") for line in record["lines"]}
        for item in page["texts"] + page["onomatopoeia"]:
            item["translation"] = by_source.get(item["id"])
    if error is not None and len(failed) == sum(1 for record in llm_pages if record["lines"]):
        raise error
    return format_fail, failed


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
    None for pages with nothing to erase or draw, which are kept as they are.
    A page whose only translations are sound effects is still returned so
    they can be drawn on it (as rendered, if INPAINT_ONOMATOPOEIA is off).
    """
    source = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        cleaned = []
        for page, layout in zip(source, pages):
            started = time.perf_counter()
            items = [text for text in layout["texts"] if text["translation"]]
            captions = [effect for effect in layout["onomatopoeia"] if effect["translation"]]
            if INPAINT_ONOMATOPOEIA:
                items += captions
            if not (items or captions) or page.rect.height <= 0:
                cleaned.append(None)
                if LOG_STAGE_DETAILS:
                    current_app.logger.info("Inpainting page %s: nothing to erase, page kept as it is.",
                                            layout["page_number"])
                continue
            scale = INPAINT_RENDER_HEIGHT / page.rect.height
            gray = _render_gray(page, scale)
            strokes = np.zeros(gray.shape, bool)
            boxes, by_stroke, by_box = [], [], []
            for item in items:
                box = _erase_box(item, scale)
                typography = item.get("typography")
                if typography:
                    typography = {**typography, "font_size": typography["font_size"] * scale}
                text_box = [value * scale for value in item["bbox"]]
                glyphs = _stroke_mask(gray, box, text_box, typography)
                if glyphs is None:
                    boxes.append(box)
                    by_box.append(item["id"])
                else:
                    strokes |= glyphs
                    by_stroke.append(item["id"])
            mask = boxes_to_mask(gray.shape[:2], boxes, polygons=None) | strokes
            cleaned.append((scale, inpaint_page(get_inpainter(), gray, mask) if mask.any() else gray))
            if LOG_STAGE_DETAILS:
                kept = [text["id"] for text in layout["texts"] if not text["translation"]]
                current_app.logger.info(
                    "Inpainting page %s: erased %s items, mask %.2f%% of %sx%s px (%.1f s).\n"
                    "    stroke by stroke: %s\n    whole box:        %s\n    kept (untranslated): %s",
                    layout["page_number"], len(items), 100 * mask.mean(), gray.shape[1], gray.shape[0],
                    time.perf_counter() - started,
                    " ".join(by_stroke) or "-", " ".join(by_box) or "-", " ".join(kept) or "-",
                )
        return cleaned
    finally:
        source.close()


def segment_page_balloons(pdf_bytes, cleaned):
    """Balloon masks per cleaned page (at its inpainting scale), from the ORIGINAL page.

    Returns one list of masks per page (None for pages that are not typeset), or None when
    segmentation is off or the model files are missing (the typesetter then uses flood fill).
    """
    if not SEGMENT_BALLOONS or not any(entry is not None for entry in cleaned):
        return None
    if not balloon_segmenter.available():
        current_app.logger.warning("Balloon segmentation model not found in %s; typesetting uses flood fill.",
                                   balloon_segmenter.MODEL_DIR)
        return None
    source = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        balloons = []
        for page, entry in zip(source, cleaned):
            if entry is None:
                balloons.append(None)
                continue
            balloons.append(balloon_segmenter.segment_balloons(_render_gray(page, entry[0])))
        return balloons
    finally:
        source.close()


def typeset_pages(cleaned, pages, balloons=None):
    """Render every translation onto its cleaned page; returns the pages and a report per text."""
    results, report = [], []
    balloons = balloons or [None] * len(cleaned)
    for entry, layout, page_balloons in zip(cleaned, pages, balloons):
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
        for effect in layout["onomatopoeia"]:
            if effect["translation"]:
                items.append({
                    "id": effect["id"],
                    "bbox": [value * scale for value in effect["bbox"]],
                    "text": effect["translation"],
                    "typography": None,
                    "kind": "sfx",
                })
        image, page_report = typeset_page(Image.fromarray(gray), items, balloons=page_balloons)
        results.append((scale, np.array(image)))
        report.extend({**item, "page": layout["page_number"]} for item in page_report)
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


def log_stage(lines):
    """Log a stage summary from manga_log; with LOG_STAGE_DETAILS also its per-page details."""
    current_app.logger.info("\n".join(lines) if LOG_STAGE_DETAILS else lines[0])


@manga_bp.route('/translate', methods=['POST'])
def translate():
    global _device_logged
    if not _device_logged:
        import torch
        current_app.logger.info(
            "Inference device: %s",
            f"GPU ({torch.cuda.get_device_name(0)})" if torch.cuda.is_available() else "CPU",
        )
        _device_logged = True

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

    pipeline_started = time.perf_counter()

    # YOLO DETECTION
    started = time.perf_counter()
    try:
        detections = detect_manga_pages(pdf_bytes)
    except FileNotFoundError:
        current_app.logger.exception("YOLO model file is missing.")
        return jsonify({"error": "The detection model is not available on the server."}), 500
    log_stage(manga_log.detection_lines(detections, time.perf_counter() - started))

    # READING ORDER
    started = time.perf_counter()
    pages = build_page_layouts(pdf_bytes, detections)
    log_stage(manga_log.layout_lines(pages, time.perf_counter() - started))

    # OCR (fine-tuned manga-ocr, ONNX INT8)
    started = time.perf_counter()
    try:
        read_page_texts(pdf_bytes, pages)
    except FileNotFoundError:
        current_app.logger.exception("OCR model files are missing.")
        return jsonify({"error": "The OCR model is not available on the server."}), 500
    log_stage(manga_log.ocr_lines(pages, time.perf_counter() - started))

    # TYPOGRAPHY ANALYSIS (Canny + OpenCV on the original Japanese text)
    started = time.perf_counter()
    analyze_page_typography(pdf_bytes, pages)
    log_stage(manga_log.typography_lines(pages, time.perf_counter() - started))

    # SPEAKER-TO-TEXT (GATv2)
    started = time.perf_counter()
    try:
        attribute_speakers(pdf_bytes, pages)
    except FileNotFoundError:
        current_app.logger.exception("GATv2 speaker model file is missing.")
        return jsonify({
            "error": "The speaker attribution model is not available on the server."
        }), 500
    log_stage(manga_log.speaker_lines(pages, time.perf_counter() - started, SPEAKER_THRESHOLD))

    # CHARACTER IDENTITY (MobileNetV4 + clustering): one person id across panels and pages,
    # so the LLM sees one speaker letter per person. Optional: without the model every
    # character box stays its own person, as before.
    started = time.perf_counter()
    try:
        identify_characters(pdf_bytes, pages)
    except FileNotFoundError:
        current_app.logger.warning("Identity model is missing; every character box is treated as its own person.")
    log_stage(manga_log.identity_lines(pages, time.perf_counter() - started))

    # VISUAL CONTEXT (WD tagger on panels, and on the face and body of every speaker)
    started = time.perf_counter()
    try:
        tag_page_panels(pdf_bytes, pages)
        describe_page_characters(pdf_bytes, pages)
    except FileNotFoundError:
        current_app.logger.exception("Tagger model file is missing.")
        return jsonify({"error": "The tagger model is not available on the server."}), 500
    log_stage(manga_log.tagger_lines(pages, time.perf_counter() - started))

    # Next stages read and extend `pages` (structure: build_page_layout).
    # All stage results combined into one record per page for the LLM.
    llm_pages = build_llm_pages(pages)

    # TRANSLATION (Qwen3.5); with LOG_STAGE_DETAILS every page's JSON is logged as it finishes
    started = time.perf_counter()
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
        "Translated %s lines; %s needed the per-line fallback; pages left untranslated: %s (%.1f s).",
        sum(len(record["lines"]) for record in llm_pages),
        format_fail,
        untranslated_pages or "none",
        time.perf_counter() - started,
    )

    if request.args.get("format") == "json":
        current_app.logger.info("Pipeline finished in %.1f s (JSON output).", time.perf_counter() - pipeline_started)
        return jsonify({"pages": pages, "llm_pages": llm_pages, "untranslated_pages": untranslated_pages})

    # INPAINTING (LaMa): the rest of the pipeline continues on the cleaned pages
    started = time.perf_counter()
    try:
        cleaned = inpaint_pages(pdf_bytes, pages)
    except FileNotFoundError:
        current_app.logger.exception("LaMa inpainting model is missing.")
        return jsonify({"error": "The inpainting model is not available on the server."}), 500
    current_app.logger.info(
        "Inpainting cleaned %s of %s pages (%.1f s).",
        sum(1 for entry in cleaned if entry is not None),
        len(cleaned),
        time.perf_counter() - started,
    )

    # BALLOON SEGMENTATION (YOLO26s-seg): balloon shapes for the typesetter
    started = time.perf_counter()
    balloons = segment_page_balloons(pdf_bytes, cleaned)
    if balloons is not None:
        current_app.logger.info("Balloon segmentation found %s balloons on %s pages (%.1f s).",
                                sum(len(masks) for masks in balloons if masks), sum(1 for m in balloons if m is not None),
                                time.perf_counter() - started)

    # TEXT RENDERING & AUTOMATED TYPESETTING
    started = time.perf_counter()
    rendered, typeset_report = typeset_pages(cleaned, pages, balloons)
    log_stage(manga_log.typeset_lines(pages, typeset_report, time.perf_counter() - started))
    pdf_bytes = pages_to_pdf(pdf_bytes, rendered)
    current_app.logger.info("Pipeline finished in %.1f s.", time.perf_counter() - pipeline_started)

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