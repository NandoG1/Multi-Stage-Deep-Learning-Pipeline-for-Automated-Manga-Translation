import logging
from io import BytesIO
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image

logger = logging.getLogger(__name__)

LOGO_PATH = Path(__file__).resolve().parents[1] / "assets" / "kai-logo.svg"
MAX_COVER_EDGE = 400
MAX_READER_EDGE = 1800
# Height of the Manga109 pages the OCR, GATv2, identity and LaMa models were trained on.
MODEL_PAGE_HEIGHT = 1170


def open_pdf(pdf_bytes):
    return pymupdf.open(stream=pdf_bytes, filetype="pdf")


def render_page(page, scale):
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)


def render_page_gray(page, scale):
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY, alpha=False)
    gray = np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.stride)[:, :pixmap.width]
    return np.ascontiguousarray(gray)


def reader_scale(page):
    """Scale that renders the longest side of a page at MAX_READER_EDGE pixels."""
    edge = max(page.rect.width, page.rect.height)
    return MAX_READER_EDGE / edge if edge > 0 else 1


def model_scale(page):
    """Scale that renders a page at the height the models were trained on."""
    return MODEL_PAGE_HEIGHT / page.rect.height


def scale_box(box, scale):
    return [value * scale for value in box]


def prepare_manga_file(file_bytes, extension):
    """Validate one uploaded file; returns (PDF bytes, JPEG cover, page count)."""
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
            document = open_pdf(pdf_bytes)

        if document.page_count < 1:
            document.close()
            raise ValueError("The uploaded file does not contain any pages.")

        page = document.load_page(0)
        edge = max(page.rect.width, page.rect.height)
        scale = min(1, MAX_COVER_EDGE / edge) if edge > 0 else 1
        cover_bytes = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("jpeg")
        page_count = document.page_count
        document.close()
        return pdf_bytes, cover_bytes, page_count
    except ValueError:
        raise
    except (pymupdf.FileDataError, RuntimeError) as error:
        raise ValueError("Unable to process this file. Upload a valid PDF, PNG, or JPG.") from error


def combine_manga_files(files):
    """Join (file bytes, extension) pairs into one PDF, in the given order."""
    combined = pymupdf.open()
    try:
        for file_bytes, extension in files:
            pdf_bytes, _, _ = prepare_manga_file(file_bytes, extension)
            with open_pdf(pdf_bytes) as document:
                combined.insert_pdf(document)
        return combined.tobytes(garbage=3, deflate=True)
    except (pymupdf.FileDataError, RuntimeError) as error:
        logger.exception("Could not combine the uploaded manga files.")
        raise ValueError("Unable to combine the uploaded manga files.") from error
    finally:
        combined.close()


def render_page_jpeg(pdf_bytes, page_number):
    """One page (counted from 1) as JPEG bytes, or None when the PDF has no such page."""
    with open_pdf(pdf_bytes) as document:
        if page_number > document.page_count:
            return None
        page = document.load_page(page_number - 1)
        scale = min(2, reader_scale(page))
        return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("jpeg")


def pages_to_pdf(pdf_bytes, rendered):
    """Replace every processed page with its image; pages without one (None) are copied unchanged."""
    output = pymupdf.open()
    try:
        with open_pdf(pdf_bytes) as source:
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


def add_page_watermark(pdf_bytes):
    with pymupdf.open(stream=LOGO_PATH.read_bytes(), filetype="svg") as logo:
        logo_pdf = open_pdf(logo.convert_to_pdf())
    try:
        with open_pdf(pdf_bytes) as document:
            for page in document:
                shorter_side = min(page.rect.width, page.rect.height)
                size, margin = shorter_side * 0.14, shorter_side * 0.035
                logo_rect = pymupdf.Rect(
                    page.rect.x1 - size - margin,
                    page.rect.y1 - size - margin,
                    page.rect.x1 - margin,
                    page.rect.y1 - margin,
                )
                page.show_pdf_page(logo_rect, logo_pdf, 0, keep_proportion=True, overlay=True)
            return document.tobytes(garbage=3, deflate=True)
    finally:
        logo_pdf.close()
