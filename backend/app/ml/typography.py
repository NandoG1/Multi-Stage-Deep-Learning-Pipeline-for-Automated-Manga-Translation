"""Typography analysis of the original Japanese text with Canny and OpenCV (Bab 3.2.7).

Runs on the page before inpainting. For every text box it estimates:
- font_size: the size of one Japanese character, from the ink columns
  (vertical text) or rows (horizontal text); a column is where the ink density
  reaches DENSITY_RATIO of the densest one, so stray furigana or long-vowel
  marks between columns do not join them, and narrow furigana columns are ignored,
- stroke: the stroke thickness, 2 * ink area / Canny edge length (a stroke of
  length L and width W covers L * W pixels and has two edges of length L),
- font_weight: "bold" when stroke / font_size reaches BOLD_RATIO, else "regular",
- color / background: median gray level of the ink and of the rest of the box.
The typesetter uses these to pick the font weight, cap the font size and pick
the text colour; the font family stays the standard comic font (thesis scope).
"""
import cv2
import numpy as np

CANNY_LOW, CANNY_HIGH = 50, 150
# Between regular (Noto Sans/Serif JP, ratio <= 0.087) and bold Japanese fonts
# (Zen Maru Gothic Bold, M PLUS Rounded Bold, ratio >= 0.128) rendered at 18-36 px.
BOLD_RATIO = 0.105
DENSITY_RATIO = 0.2
FURIGANA_RATIO = 0.6
GAP_TOLERANCE = 2
# Manga text is almost always vertical; only clearly wide boxes are horizontal.
HORIZONTAL_ASPECT = 1.5
# Sizes below median / OUTLIER_FACTOR are punctuation-only text such as "．．．".
# Large sizes are kept (shouting is drawn big) unless the box could not hold
# the OCR text at that size, which means the ink mask caught artwork.
OUTLIER_FACTOR = 2.0
MIN_CAPACITY = 0.5


def _ink_mask(crop):
    border = np.concatenate([crop[0], crop[-1], crop[:, 0], crop[:, -1]])
    _, binary = cv2.threshold(crop, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return binary == 0 if np.median(border) >= 128 else binary == 255


def _runs(profile):
    """Lengths of the True runs of a 1-D profile, bridging gaps of up to GAP_TOLERANCE pixels."""
    closed = cv2.morphologyEx(
        profile.astype(np.uint8)[None], cv2.MORPH_CLOSE, np.ones((1, 2 * GAP_TOLERANCE + 1), np.uint8)
    )[0].astype(bool)
    edges = np.diff(np.concatenate([[0], closed.astype(np.int8), [0]]))
    return np.flatnonzero(edges == -1) - np.flatnonzero(edges == 1)


def analyze_text(gray, bbox, text=None):
    """Typography of one text box; `gray` is the uninpainted page, `bbox` is xyxy in its pixels.

    `text` (the OCR result) is used to check that the measured size is plausible.
    """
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
    """Replace implausible character sizes on one page with the page median.

    The weight is re-evaluated with the median size; `size_from_page` marks
    the texts whose size was replaced. Entries may be None and are kept.
    """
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
