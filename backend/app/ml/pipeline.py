import logging
import time
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from threading import Lock

import pymupdf
import torch

from app.ml.automated_typesetter import typeset_pages
from app.ml.balloon_segmenter import segment_page_balloons
from app.ml.character_identity import identify_characters
from app.ml.context_aware_translator import TranslationError, build_llm_pages, translate_pages
from app.ml.debug_overlay import draw_detections, draw_speaker_links
from app.ml.manga_element_detector import detect_manga_pages
from app.ml.manga_lama import inpaint_pages
from app.ml.manga_ocr import read_page_texts
from app.ml.manga_pdf import add_page_watermark, pages_to_pdf
from app.ml.manga_tagger import tag_page_panels
from app.ml.page_layout import build_page_layouts
from app.ml.speaker_to_text import attribute_speakers
from app.ml.typography_analysis import analyze_page_typography
from app.ml.visual_context import describe_page_characters

logger = logging.getLogger(__name__)

DRAW_DETECTIONS = False
DRAW_SPEAKERS = False

# One GPU: uploads that arrive together are translated one after the other.
_run_lock = Lock()


class PipelineError(RuntimeError):
    def __init__(self, message, status=500):
        super().__init__(message)
        self.status = status


@dataclass
class PipelineResult:
    pages: list
    llm_pages: list
    untranslated_pages: list
    timings: dict
    pdf_bytes: bytes | None = None


@lru_cache(maxsize=1)
def _log_device():
    device = f"GPU ({torch.cuda.get_device_name(0)})" if torch.cuda.is_available() else "CPU"
    logger.info("Inference device: %s", device)


@contextmanager
def _stage(timings, name, model=None):
    """Time one stage; a missing file of `model` becomes a PipelineError the client can show."""
    started = time.perf_counter()
    try:
        yield
    except FileNotFoundError as error:
        if model is None:
            raise
        logger.exception("The %s model files are missing.", model)
        raise PipelineError(f"The {model} model is not available on the server.") from error
    timings[name] = round(time.perf_counter() - started, 2)
    logger.info("%s finished in %.2f s.", name, timings[name])


def _identify_characters(pdf_bytes, pages):
    try:
        identify_characters(pdf_bytes, pages)
    except FileNotFoundError:
        logger.warning("Identity model is missing; every character box is treated as its own person.")


def _translate_pages(pages, llm_pages):
    try:
        format_fail, untranslated_pages = translate_pages(pages, llm_pages)
    except (OSError, TranslationError) as error:
        logger.exception("Translation failed.")
        if getattr(error, "daily_quota", False):
            raise PipelineError("The translation API's daily quota is used up; try again later.", 503) from error
        raise PipelineError("The translation model is not available on the server.") from error
    logger.info("Translated %s lines (%s one by one); pages left untranslated: %s.",
                sum(len(record["lines"]) for record in llm_pages), format_fail, untranslated_pages or "none")
    return untranslated_pages


def translate_manga(pdf_bytes, render=True):
    """Run the whole pipeline on a manga PDF; without `render` it stops after the translation."""
    with _run_lock:
        return _translate_manga(pdf_bytes, render)


def _translate_manga(pdf_bytes, render):
    _log_device()
    timings = {}
    started = time.perf_counter()

    with _stage(timings, "detection", "detection"):
        detections = detect_manga_pages(pdf_bytes)
    with _stage(timings, "reading_order"):
        pages = build_page_layouts(pdf_bytes, detections)
    with _stage(timings, "ocr", "OCR"):
        read_page_texts(pdf_bytes, pages)
    with _stage(timings, "typography"):
        analyze_page_typography(pdf_bytes, pages)
    with _stage(timings, "speaker", "speaker attribution"):
        attribute_speakers(pdf_bytes, pages)
    with _stage(timings, "identity"):
        _identify_characters(pdf_bytes, pages)
    with _stage(timings, "tagger", "tagger"):
        tag_page_panels(pdf_bytes, pages)
        describe_page_characters(pdf_bytes, pages)
    with _stage(timings, "translation"):
        llm_pages = build_llm_pages(pages)
        untranslated_pages = _translate_pages(pages, llm_pages)

    result = PipelineResult(pages, llm_pages, untranslated_pages, timings)
    if render:
        with _stage(timings, "inpainting", "inpainting"):
            cleaned = inpaint_pages(pdf_bytes, pages)
        with _stage(timings, "balloon_segmentation"):
            balloons = segment_page_balloons(pdf_bytes, cleaned)
        with _stage(timings, "typesetting"):
            rendered, _ = typeset_pages(cleaned, pages, balloons)
        output = pages_to_pdf(pdf_bytes, rendered)
        if DRAW_DETECTIONS:
            output = draw_detections(output, detections)
        if DRAW_SPEAKERS:
            output = draw_speaker_links(output, pages)
        try:
            result.pdf_bytes = add_page_watermark(output)
        except (pymupdf.FileDataError, RuntimeError) as error:
            logger.exception("Could not watermark the translated manga.")
            raise PipelineError("Unable to prepare the manga preview.") from error

    timings["total"] = round(time.perf_counter() - started, 2)
    logger.info("Pipeline finished in %.2f s.", timings["total"])
    return result
