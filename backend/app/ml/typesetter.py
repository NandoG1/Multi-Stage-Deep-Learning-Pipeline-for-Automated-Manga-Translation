"""Text rendering and automated typesetting (Bab 3.2.10 / 4.2.8).

Ported from the research repo (typeset/layout.py and typeset/typesetter.py), then reworked:
1. Area of each text.
   - balloon_regions: with balloon masks from the segmentation model
     (app/ml/balloon_segmenter.py), the balloon covering the text box is its area,
     holes filled and eroded by SEG_MARGIN. Texts sharing one balloon (Japanese
     columns detected separately) are joined into one block in reading order,
     repeated translations dropped.
   - balloon_region (research version, fallback without a mask): on the CLEANED
     page, the bright component around the text box (flood fill in a window
     around it). If it leaks (open balloon or text on artwork) the box itself is
     used, widened for narrow vertical boxes. Several texts in one such area keep
     the part nearer to their own box (OWN_CELL).
2. fit_text: the LARGEST font size (binary search plus a few sizes above) at
   which all text fits. Each line is as wide as the area is at that height
   (oval balloon -> middle lines wider), the block is centred for every line
   count tried (the research version only grew it downwards from the centre, so
   long texts shrank to fit the lower half of the balloon), the chosen lines are
   re-broken to fill their widths evenly, and words that are too long are
   hyphenated with Indonesian rules (pyphen, id_ID).
3. Size: one dialogue size per page (SIZE_POLICY "page": median of the sizes
   that fit the page's balloons x PAGE_SIZE_SLACK), so short texts do not blow up
   and long ones shrink only as far as their balloon needs. The research version
   capped every text at its original character size x 1.2.
4. render: draws the lines. The typography analysis of the original text
   (app/ml/typography.py) chooses the font weight (Comic Neue Regular / Bold)
   and gives the text colour. Outline rules: inside a bright balloon no
   outline; on artwork or a dark background an outline in the opposite colour
   so the text stays readable.
Evaluation and ablation of these steps: skripsi/bab4_hasil/typeset (README.md).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

try:
    import pyphen
    _HYPH = pyphen.Pyphen(lang="id_ID")
except Exception:  # without pyphen, long words are cut per character
    _HYPH = None

FONT_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"
FONTS = {"regular": FONT_DIR / "ComicNeue-Regular.ttf", "bold": FONT_DIR / "ComicNeue-Bold.ttf"}
DEFAULT_WEIGHT = "bold"
MIN_SIZE = 10
MAX_SIZE = 40
# Latin font size relative to the measured Japanese character size (glyph ink
# extent, roughly 85-90% of the em), used as the upper bound for the fit.
SIZE_FROM_JAPANESE = 1.2
LINE_SPACING = 1.15
HYPHENATE = True
# Words shorter than this are never hyphenated, and a hyphenated layout is
# chosen only if its font size beats the unhyphenated one by more than
# HYPHEN_COST x its size per hyphen (research version: HYPHEN_PENALTY px, used
# when HYPHEN_COST is None; with larger text that made hyphens too cheap).
# A word gets at most MAX_WORD_HYPHENS syllable breaks ("Syu-kur-lah" never;
# a name's own hyphens, "Nari-shima-san", are always allowed).
MIN_HYPHEN_WORD = 7
HYPHEN_PENALTY = 3
HYPHEN_COST = 0.15
MAX_WORD_HYPHENS = 1
# skip pyphen breaks between a consonant and the following vowel (Indonesian V-CV syllables)
SYLLABLE_RULE = True
# text that does not fit even at MIN_SIZE keeps its words whole (or broken at syllables) instead of
# cutting them per character
OVERFLOW_WHOLE_WORDS = True
# sizes above the binary-search result that are tried as well (fit is not monotonic in the size)
FIT_PROBE = 3
# re-break the chosen lines so they fill their widths evenly (no lone word on the last line)
BALANCE_LINES = True
UPPERCASE = False
MIN_CONTRAST = 100
DARK_BACKGROUND = 110
# Symbols the LLM likes but Comic Neue lacks, as usual in scanlations;
# anything else the font cannot draw is dropped instead of becoming a box.
SYMBOLS = {"♪": "~", "♫": "~", "♬": "~", "♥": "~", "♡": "~", "❤": "~", "☆": "*", "★": "*",
           "「": '"', "」": '"', "『": '"', "』": '"', "・": "·"}
# Gap kept between two rendered texts, as a fraction of the font size.
TEXT_GAP = 0.3
# Sound effects: a caption in a display face (Bangers, SIL OFL) over the
# original drawing, black with a thick white outline so it reads on any art.
# Drawn last, and skipped rather than covering dialogue.
SFX_FONT = FONT_DIR / "Bangers-Regular.ttf"
SFX_SIZE = 0.6  # of the shorter side of the sound-effect box
SFX_MAX_SIZE = 56
# Balloon masks from a segmentation model (app/ml/balloon_segmenter.py), when given, replace the
# flood-fill search for dialogue: the balloon that covers most of a text box is its area, split
# between the texts when one balloon holds several.
SEG_MIN_COVER = 0.5   # share of the text box a balloon mask must cover
# Margin kept from the balloon outline, fraction of the area's shorter side. On the 68 test spreads
# 0.06 gave 22.8 px mean dialogue size against 20.9 px at 0.10 without more text touching the outline
# (2.0% vs 1.8% of balloon texts with > 1% of their pixels on dark pixels).
SEG_MARGIN = 0.06
# Japanese often splits one balloon into several text columns (separate detections, translated
# separately). True: their translations are joined in reading order and laid out as one block in
# the whole balloon; False: the balloon is split between them.
MERGE_SHARED_BALLOON = True
# Texts outside a segmented balloon whose areas contain another text's box keep only the part
# nearer to their own box, so one narration does not take its neighbour's space.
OWN_CELL = True
# Font size cap. "japanese" (research version): the original character size x SIZE_FROM_JAPANESE,
# which leaves short Indonesian text small in big balloons. "page": like a letterer, one dialogue
# size per page (median of the largest sizes that fit the page's balloons) x PAGE_SIZE_SLACK; a
# text drawn larger in the original keeps its larger cap.
SIZE_POLICY = "page"
PAGE_SIZE_SLACK = 1.2


@dataclass
class Region:
    mask: np.ndarray          # bool, local coordinates
    x0: int                   # offset to page coordinates
    y0: int
    is_balloon: bool
    background: int           # median brightness of the area


@dataclass
class Layout:
    font_size: int
    lines: list[tuple[str, int, int]] = field(default_factory=list)  # (text, centre x, top y) in page pixels
    fits: bool = True
    line_height: int = 0
    hyphens: int = 0


@lru_cache(maxsize=256)
def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


@lru_cache(maxsize=8)
def _codepoints(path: str) -> frozenset[int]:
    from fontTools.ttLib import TTFont
    return frozenset(TTFont(path)["cmap"].getBestCmap())


def renderable(text: str, font_path: str) -> str:
    """Text the font can draw: NFKC (full-width ！？～ to ASCII), symbol fallbacks, unknown glyphs dropped."""
    text = "".join(SYMBOLS.get(char, char) for char in unicodedata.normalize("NFKC", text))
    available = _codepoints(font_path)
    text = " ".join("".join(char for char in text if char.isspace() or ord(char) in available).split())
    return re.sub(r" ([~*]+)(?= |$)", r"\1", text)  # "Kyaaa! ~" stays on one line


def _window(shape, x1, y1, x2, y2, window):
    h, w = shape
    bw, bh = max(1, x2 - x1), max(1, y2 - y1)
    return (max(0, int(x1 - window * bw)), max(0, int(y1 - window * bh)),
            min(w, int(x2 + window * bw)), min(h, int(y2 + window * bh)))


def _solidity(component: np.ndarray) -> float:
    contours, _ = cv2.findContours(component.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    hull_area = cv2.contourArea(cv2.convexHull(np.concatenate(contours))) if contours else 0.0
    return float(component.sum()) / hull_area if hull_area > 0 else 0.0


def _hole_fraction(component: np.ndarray) -> float:
    """Share of the component's outline area that is not part of it (drawn lines inside)."""
    contours, _ = cv2.findContours(component.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros(component.shape, np.uint8)
    cv2.drawContours(filled, contours, -1, 1, thickness=cv2.FILLED)
    return 1.0 - float(component.sum()) / max(int(filled.sum()), 1)


def _clean_area(component: np.ndarray, min_solidity: float, max_holes: float) -> bool:
    """A balloon interior is roughly convex and, once the text is erased, has little drawing inside."""
    return _solidity(component) >= min_solidity and _hole_fraction(component) <= max_holes


def _filled(component: np.ndarray) -> np.ndarray:
    """The component with its holes filled, so thin lines inside do not cut the text lines."""
    contours, _ = cv2.findContours(component.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros(component.shape, np.uint8)
    cv2.drawContours(filled, contours, -1, 1, thickness=cv2.FILLED)
    return filled.astype(bool)


def balloon_region(gray: np.ndarray, bbox, bright: int = 200, windows: tuple[float, ...] = (1.0, 2.0, 3.0),
                   margin_frac: float = 0.08, min_fill: float = 0.5, max_area_ratio: float = 20.0,
                   min_solidity: float = 0.8, max_holes: float = 0.08, clean_holes: float = 0.02,
                   min_white: float = 0.6,
                   min_part_solidity: float = 0.7,
                   grow: float = 0.3, widen_vertical: bool = True, light: bool = True) -> Region:
    """Balloon interior around `bbox` on the cleaned page, or the (widened) box itself.

    The research version searches one window (box +- 1x its size). A narrow
    vertical box often has a window narrower than its balloon, so the flood
    fill touches the window edge and the balloon is missed; larger windows are
    tried before giving up. A component is accepted only if it is not much
    larger than the box and roughly convex like a balloon (solidity), which
    rejects open balloons that leak into the white panel background; touching
    the page edge is allowed. Without a balloon the (widened) box is used,
    restricted to its white part when most of it is white. `light=False`
    (the original text sat on a dark background) skips both white searches.
    """
    x1, y1, x2, y2 = [int(round(v)) for v in bbox]
    bw, bh = max(1, x2 - x1), max(1, y2 - y1)
    is_balloon = False
    region = None
    for window in windows if light else ():
        wx1, wy1, wx2, wy2 = _window(gray.shape, x1, y1, x2, y2, window)
        win = gray[wy1:wy2, wx1:wx2]
        white = (win >= bright).astype(np.uint8)
        n, labels = cv2.connectedComponents(white, connectivity=4)
        # the label covering most of the box (the box centre can fall on leftover dark pixels)
        inside = labels[max(0, y1 - wy1):y2 - wy1, max(0, x1 - wx1):x2 - wx1]
        vals, counts = np.unique(inside[inside > 0], return_counts=True)
        if not len(vals):
            break
        comp = labels == vals[np.argmax(counts)]
        # Touching the window edge means the area leaks; touching the page edge
        # does not (balloons are often cut by the page edge).
        height, width = gray.shape
        touches = ((comp[0].any() and wy1 > 0) or (comp[-1].any() and wy2 < height)
                   or (comp[:, 0].any() and wx1 > 0) or (comp[:, -1].any() and wx2 < width))
        if touches:
            continue
        if (counts.max() / max(inside.size, 1) >= min_fill and comp.sum() <= max_area_ratio * bw * bh
                and _clean_area(comp, min_solidity, max_holes)):
            # drawing inside (window frames, specks) is covered by the text, with an outline
            region, is_balloon = _filled(comp), _hole_fraction(comp) <= clean_holes
        break
    shaped = region is not None
    if region is None:  # no balloon: use the original box in the first window
        wx1, wy1, wx2, wy2 = _window(gray.shape, x1, y1, x2, y2, windows[0])
        win = gray[wy1:wy2, wx1:wx2]
        white = (win >= bright).astype(np.uint8)
        region = np.zeros_like(win, bool)
        rx1, rx2 = x1, x2
        if widen_vertical and bh > 1.5 * bw:
            # a vertical Japanese box is narrow; horizontal Indonesian text needs more width
            new_w = int(min(0.8 * bh, 2.5 * bw))
            cxp = (x1 + x2) // 2
            rx1, rx2 = max(wx1, cxp - new_w // 2), min(wx2, cxp + new_w // 2)
        region[max(0, y1 - wy1):y2 - wy1, max(0, rx1 - wx1):rx2 - wx1] = True
        # Open or jagged balloon: use the white area connected to the box,
        # within a slightly grown box, so the text can use the balloon around
        # it without crossing the outline or nearby drawn effects.
        gx, gy = int(grow * (rx2 - rx1)), int(grow * bh)
        grown = np.zeros_like(region)
        grown[max(0, y1 - gy - wy1):y2 + gy - wy1, max(0, rx1 - gx - wx1):rx2 + gx - wx1] = True
        candidate = grown & (cv2.morphologyEx(white, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) > 0)
        n, parts = cv2.connectedComponents(candidate.astype(np.uint8), connectivity=4)
        in_box = parts[region]
        in_box = in_box[in_box > 0]
        if light and len(in_box):
            part = parts == np.bincount(in_box).argmax()
            # the original text must sit mostly on this white area (a balloon
            # narrower than the widened box is fine); scattered white bits
            # (text over artwork) would scatter the lines
            box = np.zeros_like(region)
            box[max(0, y1 - wy1):y2 - wy1, max(0, x1 - wx1):x2 - wx1] = True
            if (part & box).sum() >= min_white * box.sum() and _clean_area(part, min_part_solidity, max_holes):
                region, shaped = _filled(part), True
    ys, xs = np.where(region)
    m = int(margin_frac * min(xs.max() - xs.min() + 1, ys.max() - ys.min() + 1))
    if (is_balloon or shaped) and m > 0:
        # zero border so the margin is also kept from the page edge
        eroded = cv2.erode(region.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * m + 1, 2 * m + 1)),
                           borderType=cv2.BORDER_CONSTANT, borderValue=0) > 0
        if eroded.sum() > 0.3 * region.sum():
            region = eroded
    bg = int(np.median(win[region])) if region.any() else 255
    return Region(region, wx1, wy1, is_balloon, bg)


def _mask_region(gray: np.ndarray, mask: np.ndarray, x0: int, y0: int, margin_frac: float | None = None) -> Region | None:
    """Region from a balloon mask (local coordinates at x0, y0): holes filled, eroded by the margin."""
    margin_frac = SEG_MARGIN if margin_frac is None else margin_frac
    filled = _filled(mask)
    if not filled.any():
        return None
    ys, xs = np.where(filled)
    m = int(margin_frac * min(xs.max() - xs.min() + 1, ys.max() - ys.min() + 1))
    region = filled
    if m > 0:
        eroded = cv2.erode(filled.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * m + 1, 2 * m + 1)),
                           borderType=cv2.BORDER_CONSTANT, borderValue=0) > 0
        if eroded.sum() > 0.3 * filled.sum():
            region = eroded
    h, w = mask.shape
    background = int(np.median(gray[y0:y0 + h, x0:x0 + w][region]))
    return Region(region, x0, y0, True, background)


def _letters(text: str) -> str:
    return "".join(char for char in text.lower() if char.isalnum())


def join_balloon_texts(texts: list[str]) -> str:
    """Translations of the columns of one balloon, in reading order, as one text.

    The LLM sees the whole page and often puts the full sentence on the first of two columns
    that were one sentence, then repeats it (or part of it) on the next; a translation whose
    letters are already contained in the joined text is dropped, and one that contains the
    joined text replaces it.
    """
    joined = ""
    for text in texts:
        text = " ".join(text.split())
        if not text:
            continue
        if not joined:
            joined = text
        elif _letters(text) and _letters(text) in _letters(joined):
            continue
        elif _letters(joined) in _letters(text):
            joined = text
        else:
            joined = f"{joined} {text}"
    return joined


def _box_distance(bbox, gx: np.ndarray, gy: np.ndarray) -> np.ndarray:
    """Distance of every pixel (gx, gy grids) to a box (0 inside it)."""
    x1, y1, x2, y2 = bbox
    dx = np.maximum(np.maximum(x1 - gx, 0), gx - x2)
    dy = np.maximum(np.maximum(y1 - gy, 0), gy - y2)
    return np.hypot(dx, dy)


def balloon_owners(shape, items: list[dict], balloons: list[np.ndarray]) -> dict[int, list[int]]:
    """Balloon index -> the dialogue items (indices, reading order) whose box it covers by SEG_MIN_COVER."""
    if not balloons:
        return {}
    stack = np.stack(balloons)
    height, width = shape
    owner = {}
    for index, item in enumerate(items):
        if item.get("kind") == "sfx":
            continue
        x1, y1, x2, y2 = [int(round(v)) for v in item["bbox"]]
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(width, x2), min(height, y2)
        if x2 <= x1 or y2 <= y1:
            continue
        cover = stack[:, y1:y2, x1:x2].reshape(len(stack), -1).mean(axis=1)
        k = int(np.argmax(cover))
        if cover[k] >= SEG_MIN_COVER:
            owner.setdefault(k, []).append(index)
    return owner


def balloon_regions(gray: np.ndarray, items: list[dict], balloons: list[np.ndarray],
                    merge: bool = False) -> tuple[dict[int, Region], dict[int, list[int]]]:
    """Region per dialogue item (index) that lies in a segmented balloon (page-size bool masks).

    A balloon holding several texts is split between them (each pixel to the nearest box) or, with
    `merge`, may be one area for all of them (the caller joins the texts in reading order, as a
    letterer would). It is merged when the translations repeat each other (one sentence the LLM
    spread over the columns) or when the joined text fits larger than the smallest of the split
    texts; two balloons drawn joined (two speakers, one mask) stay split, each text in its lobe.
    Returns the regions and, for merged balloons, {first item: all items}.
    """
    regions, groups = {}, {}
    for k, members in balloon_owners(gray.shape, items, balloons).items():
        ys, xs = np.where(balloons[k])
        bx0, by0, bx1, by1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
        local = balloons[k][by0:by1, bx0:bx1]
        if len(members) == 1:
            cells = {members[0]: _mask_region(gray, local, int(bx0), int(by0))}
        else:
            gy, gx = np.mgrid[by0:by1, bx0:bx1]
            nearest = np.argmin(np.stack([_box_distance(items[i]["bbox"], gx, gy) for i in members]), axis=0)
            cells = {index: _mask_region(gray, local & (nearest == j), int(bx0), int(by0))
                     for j, index in enumerate(members)}
            if merge:
                whole = _mask_region(gray, local, int(bx0), int(by0))
                if whole is not None and _merge_better(items, members, whole, cells):
                    cells = {members[0]: whole}
                    groups[members[0]] = members
        for index, region in cells.items():
            if region is not None:
                regions[index] = region
    return regions, groups


def _item_font(item: dict) -> str:
    typography = item.get("typography")
    weight = typography["font_weight"] if typography else DEFAULT_WEIGHT
    return str(FONTS.get(weight, FONTS[DEFAULT_WEIGHT]))


def _merge_better(items: list[dict], members: list[int], whole: Region, cells: dict) -> bool:
    texts = [items[i]["text"] for i in members]
    joined = join_balloon_texts(texts)
    if joined != " ".join(" ".join(text.split()) for text in texts):
        return True  # a repeated translation was dropped: the columns are one utterance
    if any(cells[i] is None for i in members):
        return True

    def size(text, region, font_path):
        layout = fit_text(renderable(text, font_path), region, font_path, MIN_SIZE, MAX_SIZE)
        return layout.font_size if layout.fits else 0

    font_path = _item_font(items[members[0]])
    split = min(size(items[i]["text"], cells[i], _item_font(items[i])) for i in members)
    return size(joined, whole, font_path) > split


def _own_cell(region: Region, bbox, others: list) -> Region:
    """The part of a region nearer to its own text box than to the other boxes inside it."""
    h, w = region.mask.shape
    gy, gx = np.mgrid[region.y0:region.y0 + h, region.x0:region.x0 + w]
    own = _box_distance(bbox, gx, gy)
    nearest_other = np.min(np.stack([_box_distance(other, gx, gy) for other in others]), axis=0)
    cell = region.mask & (own <= nearest_other)
    if cell.sum() < 0.2 * region.mask.sum():
        return region
    return Region(cell, region.x0, region.y0, region.is_balloon, region.background)


def _spans(mask: np.ndarray, y: int, height: int) -> tuple[int, int] | None:
    """Longest horizontal span that is free in EVERY pixel row of the band [y, y + height)."""
    if y < 0 or y + height > mask.shape[0]:
        return None
    band = mask[y:y + height].all(axis=0)
    if not band.any():
        return None
    best, start, best_span = 0, None, None
    for x, v in enumerate(np.append(band, False)):
        if v and start is None:
            start = x
        elif not v and start is not None:
            if x - start > best:
                best, best_span = x - start, (start, x)
            start = None
    return best_span


def _split_word(word: str, font, max_w: float, allow_chars: bool = True) -> list[str] | None:
    """Split a word that is too long at hyphenation points, or per character if `allow_chars`.

    Returns None when the word cannot be split at a syllable and character
    cuts are not allowed, so the caller tries a smaller font instead.
    """
    if not allow_chars and len(word.strip(".,!?-\"'")) < MIN_HYPHEN_WORD:
        return None
    pieces = []
    rest = word
    syllable_cuts = 0
    while font.getlength(rest) > max_w and len(rest) > 1:
        cut = None
        if "-" in rest.strip("-"):  # "Shin-chan": break only at its own hyphens, never "S-|sangat"
            for index in range(len(rest) - 2, 0, -1):
                left_letters = sum(char.isalnum() for char in rest[:index])
                if rest[index] == "-" and left_letters >= 2 and font.getlength(rest[:index + 1]) <= max_w:
                    cut = (rest[:index + 1], rest[index + 1:])
                    break
        elif _HYPH is not None and not (not allow_chars and MAX_WORD_HYPHENS is not None
                                        and syllable_cuts >= MAX_WORD_HYPHENS):
            syllable_cuts += 1
            for left, right in _HYPH.iterate(rest):
                if len(right.strip(".,!?-")) < 3 or len(left.strip("-")) < 3:  # no "Wa-" / "n..." splits
                    continue
                # Indonesian syllables are V-CV: a consonant before a vowel starts the next syllable,
                # so a break between them is wrong ("deng-anku" for "de-ngan-ku")
                if SYLLABLE_RULE and left[-1:].isalpha() and left[-1].lower() not in "aeiou" and right[:1].lower() in "aeiou":
                    continue
                piece = left if left.endswith("-") else left + "-"  # "Ayumi-|chan" keeps one hyphen
                if font.getlength(piece) <= max_w:
                    cut = (piece, right)
                    break
        if cut is None and not allow_chars:
            return None
        if cut is None:
            k = max(1, len(rest) - 2 if len(rest) > 3 else len(rest) - 1)
            while k > 1 and font.getlength(rest[:k] + "-") > max_w:
                k -= 1
            cut = (rest[:k] if rest[:k].endswith("-") else rest[:k] + "-", rest[k:])
        pieces.append(cut[0])
        rest = cut[1]
    return pieces + [rest]


def _fill_lines(words: list[str], mask: np.ndarray, font, y: int, lh: int, n_lines: int, hyphenate: bool):
    """Greedy lines from row y down, each as wide as the free span at its height, at most n_lines.

    Returns (lines, hyphens), or None when a word fits no span or more lines are needed.
    """
    lines, hyphens, queue = [], 0, list(words)
    while queue:
        if len(lines) == n_lines:
            return None
        span = _spans(mask, y, lh)
        if span is None:
            return None
        max_w = span[1] - span[0]
        cur = ""
        while queue:
            cand = (cur + " " + queue[0]).strip()
            if font.getlength(cand) <= max_w:
                cur = cand
                queue.pop(0)
            elif not cur:
                if not hyphenate:
                    return None
                parts = _split_word(queue[0], font, max_w, allow_chars=False)
                if parts is None:
                    return None
                queue.pop(0)
                hyphens += len(parts) - 1
                cur = parts[0]
                queue[:0] = parts[1:]
                break
            else:
                break
        if not cur or font.getlength(cur) > max_w:
            return None
        lines.append((cur, span, y))
        y += lh
    return lines, hyphens


def _balanced(words: list[str], widths: list[int], font) -> list[str] | None:
    """Words over len(widths) lines so that every line fills a similar share of its width.

    Dynamic programming over the break points, cost = sum of the squared unused share per line;
    greedy filling (fullest first lines, often one word left on the last) is a valid but
    unbalanced solution of the same problem.
    """
    n, m = len(widths), len(words)
    if n < 2 or m < n:
        return None
    length = {}

    def width(j, i):
        if (j, i) not in length:
            length[j, i] = font.getlength(" ".join(words[j:i]))
        return length[j, i]

    inf = float("inf")
    cost = [[inf] * (n + 1) for _ in range(m + 1)]
    back = [[0] * (n + 1) for _ in range(m + 1)]
    cost[0][0] = 0.0
    for k in range(1, n + 1):
        for i in range(k, m - (n - k) + 1):
            for j in range(i - 1, k - 2, -1):
                if cost[j][k - 1] == inf:
                    continue
                w = width(j, i)
                if w > widths[k - 1]:
                    break  # more words only get wider
                c = cost[j][k - 1] + (1 - w / widths[k - 1]) ** 2
                if c < cost[i][k]:
                    cost[i][k], back[i][k] = c, j
    if cost[m][n] == inf:
        return None
    lines, i = [], m
    for k in range(n, 0, -1):
        j = back[i][k]
        lines.append(" ".join(words[j:i]))
        i = j
    return lines[::-1]


def _try_layout(text: str, region: Region, font, size: int, line_spacing: float, hyphenate: bool,
                balance: bool = False) -> Layout | None:
    """Lines of `text` at this size inside the region, the block centred on the region, or None.

    The research version started from a one-line guess centred on the region and gave up as soon
    as the lines ran out of room below the centre, so long texts only fitted (at a much smaller
    size) in the lower half of the balloon. Every line count is tried, each block centred.
    """
    words = text.split()
    lh = int(size * line_spacing)
    ys, xs = np.where(region.mask)
    top, bottom = ys.min(), ys.max() + 1
    cy = int(ys.mean())
    lines = None
    for n_lines in range(1, (bottom - top) // lh + 1):
        y = max(top, min(cy - n_lines * lh // 2, bottom - n_lines * lh))
        result = _fill_lines(words, region.mask, font, y, lh, n_lines, hyphenate)
        if result is None:
            continue
        lines, hyphens = result
        if len(lines) < n_lines:  # fewer lines than planned: centre them if they still fit there
            y = max(top, min(cy - len(lines) * lh // 2, bottom - len(lines) * lh))
            centred = _fill_lines(words, region.mask, font, y, lh, len(lines), hyphenate)
            if centred is not None:
                lines, hyphens = centred
        break
    if lines is None:
        return None
    if balance and not hyphens and len(lines) > 1:
        texts = _balanced(words, [span[1] - span[0] for _, span, _ in lines], font)
        if texts is not None:
            lines = [(line, span, top_y) for line, (_, span, top_y) in zip(texts, lines)]
    # One shared centre axis (as a letterer would), moved only where a line
    # would otherwise leave its free span.
    axis = int(np.median([(span[0] + span[1]) / 2 for _, span, _ in lines]))
    placed = []
    for text, (left, right), top in lines:
        half = font.getlength(text) / 2
        cx = int(min(max(axis, left + half), right - half))
        placed.append((text, cx + region.x0, top + region.y0))
    return Layout(size, placed, True, lh, hyphens)


def _largest_fit(text, region, font_path, min_size, max_size, line_spacing, hyphenate) -> Layout | None:
    lo, hi, best = min_size, max_size, None
    while lo <= hi:
        mid = (lo + hi) // 2
        lay = _try_layout(text, region, _font(font_path, mid), mid, line_spacing, hyphenate)
        if lay is not None:
            best, lo = lay, mid + 1
        else:
            hi = mid - 1
    # fitting is not strictly monotonic in the size (line breaks change), so look a little higher
    start = best.font_size if best is not None else min_size - 1
    for size in range(start + 1, min(max_size, start + FIT_PROBE) + 1):
        lay = _try_layout(text, region, _font(font_path, size), size, line_spacing, hyphenate)
        if lay is not None:
            best = lay
    return best


def fit_text(text: str, region: Region, font_path: str, min_size: int = MIN_SIZE, max_size: int = MAX_SIZE,
             line_spacing: float = LINE_SPACING, hyphenate: bool = HYPHENATE) -> Layout:
    text = " ".join(text.split())
    if not text:
        return Layout(min_size, [], True, 0)
    candidates = [_largest_fit(text, region, font_path, min_size, max_size, line_spacing, False)]
    if hyphenate:
        candidates.append(_largest_fit(text, region, font_path, min_size, max_size, line_spacing, True))
    candidates = [layout for layout in candidates if layout is not None]
    if candidates:  # ties keep the unhyphenated layout
        if HYPHEN_COST is None:
            best = max(candidates, key=lambda layout: layout.font_size - HYPHEN_PENALTY * layout.hyphens)
        else:
            best = max(candidates, key=lambda layout: layout.font_size * (1 - HYPHEN_COST * layout.hyphens))
        if BALANCE_LINES and not best.hyphens and len(best.lines) > 1:
            size = best.font_size
            balanced = _try_layout(text, region, _font(font_path, size), size, line_spacing, False, balance=True)
            if balanced is not None and len(balanced.lines) == len(best.lines):
                return balanced
        return best
    # does not fit even at the minimum size: lay out over the region's width and mark as overflow
    ys, xs = np.where(region.mask)
    font = _font(font_path, min_size)
    max_w = max(1, xs.max() - xs.min() + 1)
    lines, cur = [], ""
    for wd in text.split():
        # syllable breaks only: a word cut per character ("Janga-n!") reads worse than one a little too wide
        parts = (_split_word(wd, font, max_w, allow_chars=not OVERFLOW_WHOLE_WORDS) if hyphenate else None) or [wd]
        for part in parts:
            cand = (cur + " " + part).strip()
            if font.getlength(cand) <= max_w or not cur:
                cur = cand
            else:
                lines.append(cur)
                cur = part
    lines.append(cur)
    lh = int(min_size * line_spacing)
    y = int(ys.mean()) - len(lines) * lh // 2
    cx = (xs.min() + xs.max()) // 2 + region.x0
    return Layout(min_size, [(ln, cx, y + k * lh + region.y0) for k, ln in enumerate(lines)], False, lh)


def _style(region: Region, typography: dict | None, font_size: int) -> tuple[int, int, int]:
    """(fill, outline width, outline colour) from the typography analysis and the cleaned background."""
    background = region.background
    if typography and abs(typography["color"] - background) >= MIN_CONTRAST:
        fill = int(typography["color"])
    else:
        fill = 255 if background < DARK_BACKGROUND else 0
    outline = 255 if fill < 128 else 0
    in_bright_balloon = region.is_balloon and background >= DARK_BACKGROUND
    width = 0 if in_bright_balloon else max(1, font_size // 8)
    return fill, width, outline


def _glyph_mask(lines, font, stroke_width: int):
    """(x0, y0, bool mask) of the pixels the rendered lines cover, for evaluation."""
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    boxes = [probe.textbbox((cx, y), line, font=font, anchor="ma", stroke_width=stroke_width) for line, cx, y in lines]
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    canvas = Image.new("L", (max(1, x1 - x0), max(1, y1 - y0)), 0)
    draw = ImageDraw.Draw(canvas)
    for line, cx, y in lines:
        draw.text((cx - x0, y - y0), line, font=font, fill=255, anchor="ma", stroke_width=stroke_width, stroke_fill=255)
    return x0, y0, np.array(canvas) > 0


def typeset_page(image: Image.Image, items: list[dict], debug: dict | None = None,
                 balloons: list[np.ndarray] | None = None) -> tuple[Image.Image, list[dict]]:
    """Render translations onto a cleaned page.

    items: {"id", "bbox": [x0, y0, x1, y1] in image pixels, "text": str,
            "typography": analyze_text() result in image pixels, or None,
            "kind": "sfx" for a sound effect (display font, placed last, skipped
            when dialogue already covers its box), otherwise dialogue}.
    balloons: optional page-size bool masks of the speech balloons (segmentation model);
            without them the balloon is searched by flood fill on the cleaned page.
    Returns the rendered image (same mode as the input) and a report per item.
    `debug` (evaluation only): filled with {"glyphs": {index: (x0, y0, mask)}, "regions": {index: Region}}.
    """
    gray = np.array(image.convert("L"))
    out = image.copy()
    draw = ImageDraw.Draw(out)
    occupied = np.zeros(gray.shape, bool)
    segmented, groups = (balloon_regions(gray, items, balloons, merge=MERGE_SHARED_BALLOON)
                         if balloons is not None else ({}, {}))
    merged = {member: head for head, members in groups.items() for member in members[1:]}

    jobs = []
    for index, item in enumerate(items):
        if index in merged:
            continue
        typography = item.get("typography")
        sfx = item.get("kind") == "sfx"
        raw = join_balloon_texts([items[member]["text"] for member in groups.get(index, [index])])
        if sfx:
            weight, font_path = "display", str(SFX_FONT)
            text = renderable(raw.upper(), font_path)
        else:
            weight = typography["font_weight"] if typography else DEFAULT_WEIGHT
            font_path = str(FONTS.get(weight, FONTS[DEFAULT_WEIGHT]))
            text = renderable(raw.upper() if UPPERCASE else raw, font_path)
            sizes = [items[m]["typography"]["font_size"] for m in groups.get(index, []) if items[m].get("typography")]
            if typography and sizes:  # a merged block keeps the largest original size as its cap
                typography = {**typography, "font_size": max(sizes)}
        if not text:
            continue
        light = not sfx and (typography is None or typography["background"] >= 128)
        region = segmented.get(index) or balloon_region(gray, item["bbox"], light=light)
        jobs.append((index, item, typography, weight, font_path, text, region, sfx))
    if OWN_CELL:  # areas found without segmentation: keep texts out of each other's space
        boxes = {job[0]: job[1]["bbox"] for job in jobs if not job[7]}
        for position, (index, item, typography, weight, font_path, text, region, sfx) in enumerate(jobs):
            if sfx or index in segmented:
                continue
            h, w = region.mask.shape
            others = []
            for other, (x1, y1, x2, y2) in boxes.items():
                cx, cy = int((x1 + x2) / 2) - region.x0, int((y1 + y2) / 2) - region.y0
                if other != index and 0 <= cx < w and 0 <= cy < h and region.mask[cy, cx]:
                    others.append((x1, y1, x2, y2))
            if others:
                jobs[position] = (index, item, typography, weight, font_path, text,
                                  _own_cell(region, item["bbox"], others), sfx)
    # balloons first: their area is the most certain, other texts give way to
    # them, and sound effects give way to all dialogue
    jobs.sort(key=lambda job: (job[7], not job[6].is_balloon, job[0]))

    page_cap = MAX_SIZE
    if SIZE_POLICY == "page":
        sizes = [fit_text(text, region, font_path, MIN_SIZE, MAX_SIZE, hyphenate=HYPHENATE).font_size
                 for _, _, _, _, font_path, text, region, sfx in jobs if not sfx and region.is_balloon]
        if sizes:
            page_cap = int(round(float(np.median(sizes)) * PAGE_SIZE_SLACK))

    reports = {}
    for index, item, typography, weight, font_path, text, region, sfx in jobs:
        max_size = MAX_SIZE
        if sfx:
            x0, y0, x1, y1 = item["bbox"]
            max_size = int(np.clip(round(SFX_SIZE * min(x1 - x0, y1 - y0)), MIN_SIZE, SFX_MAX_SIZE))
        elif SIZE_POLICY == "page":
            original = typography["font_size"] * SIZE_FROM_JAPANESE if typography else 0
            max_size = int(np.clip(max(page_cap, round(original)), MIN_SIZE, MAX_SIZE))
        elif typography:
            max_size = int(np.clip(round(typography["font_size"] * SIZE_FROM_JAPANESE), MIN_SIZE, MAX_SIZE))
        h, w = region.mask.shape
        free = region.mask & ~occupied[region.y0:region.y0 + h, region.x0:region.x0 + w]
        if free.sum() >= 0.3 * region.mask.sum():
            region = Region(free, region.x0, region.y0, region.is_balloon, region.background)
        elif sfx:
            reports[index] = {"id": item.get("id"), "kind": "sfx", "skipped": "covers dialogue"}
            continue

        # a sound effect is one drawn word: smaller rather than "TER-LONJAK"
        layout = fit_text(text, region, font_path, MIN_SIZE, max_size, hyphenate=HYPHENATE and not sfx)
        if sfx:
            fill, outline = (255, 0) if region.background < DARK_BACKGROUND else (0, 255)
            outline_width = max(2, layout.font_size // 5)
        else:
            fill, outline_width, outline = _style(region, typography, layout.font_size)
        if out.mode != "L":
            fill, outline = (fill,) * 3, (outline,) * 3
        font = _font(font_path, layout.font_size)
        gap = int(TEXT_GAP * layout.font_size)
        for line, cx, y in layout.lines:
            draw.text((cx, y), line, font=font, fill=fill, anchor="ma",
                      stroke_width=outline_width, stroke_fill=outline)
            left, top, right, bottom = draw.textbbox((cx, y), line, font=font, anchor="ma", stroke_width=outline_width)
            occupied[max(0, top - gap):bottom + gap, max(0, left - gap):right + gap] = True
        if debug is not None and layout.lines:
            debug.setdefault("glyphs", {})[index] = _glyph_mask(layout.lines, font, outline_width)
            debug.setdefault("regions", {})[index] = region
        reports[index] = {"id": item.get("id"), "kind": "sfx" if sfx else "text",
                          "font_size": layout.font_size, "max_size": max_size,
                          "font_weight": weight, "fits": layout.fits, "lines": len(layout.lines),
                          "in_balloon": region.is_balloon, "fill": fill if isinstance(fill, int) else fill[0]}
        if index in groups:
            reports[index]["merged"] = [items[member].get("id") for member in groups[index][1:]]
    for member, head in merged.items():  # joined into the first text of their balloon
        if head in reports:
            reports[member] = {**reports[head], "id": items[member].get("id"), "merged_into": items[head].get("id")}
            reports[member].pop("merged", None)
    return out, [reports[index] for index in sorted(reports)]
