import cv2
import numpy as np

from app.ml.manga_pdf import model_scale, open_pdf, render_page_gray, scale_box

CANNY_LOW, CANNY_HIGH = 50, 150
# Stroke / character size: regular Japanese fonts stay under 0.087, bold ones start at 0.128.
BOLD_RATIO = 0.105
DENSITY_RATIO = 0.2
FURIGANA_RATIO = 0.6
GAP_TOLERANCE = 2
HORIZONTAL_ASPECT = 1.5
OUTLIER_FACTOR = 2.0
MIN_CAPACITY = 0.5


def _ink_mask(crop):
    border = np.concatenate([crop[0], crop[-1], crop[:, 0], crop[:, -1]])
    _, binary = cv2.threshold(crop, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return binary == 0 if np.median(border) >= 128 else binary == 255


def _runs(profile):
    closed = cv2.morphologyEx(
        profile.astype(np.uint8)[None], cv2.MORPH_CLOSE, np.ones((1, 2 * GAP_TOLERANCE + 1), np.uint8)
    )[0].astype(bool)
    edges = np.diff(np.concatenate([[0], closed.astype(np.int8), [0]]))
    return np.flatnonzero(edges == -1) - np.flatnonzero(edges == 1)


def analyze_text(gray, bbox, text=None):
    """Typography of one text box; `gray` is the uninpainted page, `bbox` is xyxy in its pixels."""
    height, width = gray.shape
    x0, y0 = max(0, int(bbox[0])), max(0, int(bbox[1]))
    x1, y1 = min(width, int(round(bbox[2]))), min(height, int(round(bbox[3])))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return None
    crop = gray[y0:y1, x0:x1]
    ink = _ink_mask(crop)
    if not ink.any() or ink.all():
        return None

    vertical = (x1 - x0) <= HORIZONTAL_ASPECT * (y1 - y0)
    density = ink.mean(axis=0 if vertical else 1)
    runs = _runs(density >= DENSITY_RATIO * density.max())
    runs = runs[runs >= FURIGANA_RATIO * runs.max()] if len(runs) else runs
    font_size = float(np.median(runs)) if len(runs) else float(min(x1 - x0, y1 - y0))

    across, along = ((x1 - x0), (y1 - y0)) if vertical else ((y1 - y0), (x1 - x0))
    capacity = max(1, round(across / font_size)) * max(1, along // max(font_size, 1.0))
    plausible = not text or capacity >= MIN_CAPACITY * len("".join(text.split()))

    edges = cv2.Canny(crop, CANNY_LOW, CANNY_HIGH) > 0
    stroke = 2.0 * int(ink.sum()) / max(int(edges.sum()), 1)
    return {
        "plausible": bool(plausible),
        "orientation": "vertical" if vertical else "horizontal",
        "font_size": round(float(font_size), 2),
        "stroke": round(float(stroke), 2),
        "font_weight": "bold" if stroke / max(font_size, 1.0) >= BOLD_RATIO else "regular",
        "color": int(np.median(crop[ink])),
        "background": int(np.median(crop[~ink])),
    }


def harmonize_page(results):
    """Replace implausible character sizes on one page with the page median."""
    plausible = [result.pop("plausible") if result else False for result in results]
    sizes = [result["font_size"] for result, ok in zip(results, plausible) if ok]
    if not sizes:
        sizes = [result["font_size"] for result in results if result]
    if not sizes:
        return results
    median = float(np.median(sizes))
    for result, ok in zip(results, plausible):
        if not result:
            continue
        outlier = result["font_size"] < median / OUTLIER_FACTOR or not ok
        result["size_from_page"] = outlier
        if outlier:
            result["font_size"] = round(median, 2)
            result["font_weight"] = "bold" if result["stroke"] / median >= BOLD_RATIO else "regular"
    return results


def analyze_page_typography(pdf_bytes, pages):
    """Fill `typography` of every text from the original Japanese page."""
    with open_pdf(pdf_bytes) as document:
        for page, layout in zip(document, pages):
            texts = layout["texts"]
            if not texts:
                continue
            scale = model_scale(page)
            gray = render_page_gray(page, scale)
            results = harmonize_page([
                analyze_text(gray, scale_box(text["bbox"], scale), text["ja"]) for text in texts
            ])
            for text, result in zip(texts, results):
                if result:
                    result["font_size"] = round(result["font_size"] / scale, 2)
                    result["stroke"] = round(result["stroke"] / scale, 2)
                text["typography"] = result
    return pages
