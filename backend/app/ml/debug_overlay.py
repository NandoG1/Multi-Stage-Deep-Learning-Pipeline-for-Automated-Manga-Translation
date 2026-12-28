import pymupdf

from app.ml.manga_pdf import open_pdf

DETECTION_COLORS = {
    "body": (0.2, 0.5, 1.0),
    "face": (0.5, 0.2, 0.3),
    "text": (1.0, 0.1, 0.1),
    "frame": (0.1, 0.7, 0.2),
    "onomatopoeia": (1.0, 0.6, 0.0),
}
SPEAKER_LINK_COLOR = (0.85, 0.0, 0.85)


def draw_detections(pdf_bytes, detections):
    with open_pdf(pdf_bytes) as document:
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


def draw_speaker_links(pdf_bytes, pages):
    """Draw each text's reading order and a line to its predicted speaker."""
    with open_pdf(pdf_bytes) as document:
        for page, layout in zip(document, pages):
            characters = {character["id"]: character for character in layout["characters"]}
            for text in layout["texts"]:
                x0, y0, x1, y1 = text["bbox"]
                page.insert_text((x0 + 2, y1 - 2), f"#{text['order']}", fontsize=8, color=SPEAKER_LINK_COLOR)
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
