from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.ml.manga_pdf import scale_box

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
SIZE_FROM_JAPANESE = 1.2  # Latin font size relative to the Japanese character size
LINE_SPACING = 1.15
HYPHENATE = True
MIN_HYPHEN_WORD = 7
HYPHEN_PENALTY = 3
HYPHEN_COST = 0.15  # share by which a hyphenated layout must be larger, per hyphen
MAX_WORD_HYPHENS = 1
SYLLABLE_RULE = True  # Indonesian syllables are V-CV: "de-ngan-ku", never "deng-anku"
OVERFLOW_WHOLE_WORDS = True
FIT_PROBE = 3  # sizes tried above the binary-search result (fit is not monotonic)
BALANCE_LINES = True
UPPERCASE = False
MIN_CONTRAST = 100
DARK_BACKGROUND = 110
SYMBOLS = {"♪": "~", "♫": "~", "♬": "~", "♥": "~", "♡": "~", "❤": "~", "☆": "*", "★": "*",
           "「": '"', "」": '"', "『": '"', "』": '"', "・": "·"}
TEXT_GAP = 0.3
SFX_FONT = FONT_DIR / "Bangers-Regular.ttf"
SFX_SIZE = 0.6  # of the shorter side of the sound-effect box
SFX_MAX_SIZE = 56
SEG_MIN_COVER = 0.5  # share of the text box a balloon mask must cover
SEG_MARGIN = 0.06  # kept free inside the balloon outline, share of its shorter side
MERGE_SHARED_BALLOON = True  # Japanese columns of one balloon are detected as separate texts
OWN_CELL = True  # keep texts outside balloons out of each other's space
SIZE_POLICY = "page"  # one dialogue size per page; "japanese" follows each original size
PAGE_SIZE_SLACK = 1.2


@dataclass
class Region:
    mask: np.ndarray  # local coordinates, offset by (x0, y0) on the page
    x0: int
    y0: int
    is_balloon: bool
    background: int


@dataclass
class Layout:
    font_size: int
    lines: list[tuple[str, int, int]] = field(default_factory=list)  # (text, centre x, top y)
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
    return re.sub(r" ([~*]+)(?= |$)", r"\1", text)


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
    contours, _ = cv2.findContours(component.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros(component.shape, np.uint8)
    cv2.drawContours(filled, contours, -1, 1, thickness=cv2.FILLED)
    return 1.0 - float(component.sum()) / max(int(filled.sum()), 1)


def _clean_area(component: np.ndarray, min_solidity: float, max_holes: float) -> bool:
    return _solidity(component) >= min_solidity and _hole_fraction(component) <= max_holes


def _filled(component: np.ndarray) -> np.ndarray:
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
    """Balloon interior around `bbox` on the cleaned page, or the (widened) box itself."""
    x1, y1, x2, y2 = [int(round(v)) for v in bbox]
    bw, bh = max(1, x2 - x1), max(1, y2 - y1)
    is_balloon = False
    region = None
    for window in windows if light else ():
        wx1, wy1, wx2, wy2 = _window(gray.shape, x1, y1, x2, y2, window)
        win = gray[wy1:wy2, wx1:wx2]
        white = (win >= bright).astype(np.uint8)
        n, labels = cv2.connectedComponents(white, connectivity=4)
        inside = labels[max(0, y1 - wy1):y2 - wy1, max(0, x1 - wx1):x2 - wx1]
        vals, counts = np.unique(inside[inside > 0], return_counts=True)
        if not len(vals):
            break
        comp = labels == vals[np.argmax(counts)]
        height, width = gray.shape
        touches = ((comp[0].any() and wy1 > 0) or (comp[-1].any() and wy2 < height)
                   or (comp[:, 0].any() and wx1 > 0) or (comp[:, -1].any() and wx2 < width))
        if touches:
            continue
        if (counts.max() / max(inside.size, 1) >= min_fill and comp.sum() <= max_area_ratio * bw * bh
                and _clean_area(comp, min_solidity, max_holes)):
            region, is_balloon = _filled(comp), _hole_fraction(comp) <= clean_holes
        break
    shaped = region is not None
    if region is None:
        wx1, wy1, wx2, wy2 = _window(gray.shape, x1, y1, x2, y2, windows[0])
        win = gray[wy1:wy2, wx1:wx2]
        white = (win >= bright).astype(np.uint8)
        region = np.zeros_like(win, bool)
        rx1, rx2 = x1, x2
        if widen_vertical and bh > 1.5 * bw:
            new_w = int(min(0.8 * bh, 2.5 * bw))
            cxp = (x1 + x2) // 2
            rx1, rx2 = max(wx1, cxp - new_w // 2), min(wx2, cxp + new_w // 2)
        region[max(0, y1 - wy1):y2 - wy1, max(0, rx1 - wx1):rx2 - wx1] = True
        gx, gy = int(grow * (rx2 - rx1)), int(grow * bh)
        grown = np.zeros_like(region)
        grown[max(0, y1 - gy - wy1):y2 + gy - wy1, max(0, rx1 - gx - wx1):rx2 + gx - wx1] = True
        candidate = grown & (cv2.morphologyEx(white, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) > 0)
        n, parts = cv2.connectedComponents(candidate.astype(np.uint8), connectivity=4)
        in_box = parts[region]
        in_box = in_box[in_box > 0]
        if light and len(in_box):
            part = parts == np.bincount(in_box).argmax()
            box = np.zeros_like(region)
            box[max(0, y1 - wy1):y2 - wy1, max(0, x1 - wx1):x2 - wx1] = True
            if (part & box).sum() >= min_white * box.sum() and _clean_area(part, min_part_solidity, max_holes):
                region, shaped = _filled(part), True
    ys, xs = np.where(region)
    m = int(margin_frac * min(xs.max() - xs.min() + 1, ys.max() - ys.min() + 1))
    if (is_balloon or shaped) and m > 0:
        eroded = cv2.erode(region.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * m + 1, 2 * m + 1)),
                           borderType=cv2.BORDER_CONSTANT, borderValue=0) > 0
        if eroded.sum() > 0.3 * region.sum():
            region = eroded
    bg = int(np.median(win[region])) if region.any() else 255
    return Region(region, wx1, wy1, is_balloon, bg)


def _mask_region(gray: np.ndarray, mask: np.ndarray, x0: int, y0: int, margin_frac: float | None = None) -> Region | None:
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
    """Translations of the columns of one balloon, in reading order, as one text."""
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
    """Region per dialogue item (index) that lies in a segmented balloon (page-size bool masks)."""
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
        return True
    if any(cells[i] is None for i in members):
        return True

    def size(text, region, font_path):
        layout = fit_text(renderable(text, font_path), region, font_path, MIN_SIZE, MAX_SIZE)
        return layout.font_size if layout.fits else 0

    font_path = _item_font(items[members[0]])
    split = min(size(items[i]["text"], cells[i], _item_font(items[i])) for i in members)
    return size(joined, whole, font_path) > split


def _own_cell(region: Region, bbox, others: list) -> Region:
    h, w = region.mask.shape
    gy, gx = np.mgrid[region.y0:region.y0 + h, region.x0:region.x0 + w]
    own = _box_distance(bbox, gx, gy)
    nearest_other = np.min(np.stack([_box_distance(other, gx, gy) for other in others]), axis=0)
    cell = region.mask & (own <= nearest_other)
    if cell.sum() < 0.2 * region.mask.sum():
        return region
    return Region(cell, region.x0, region.y0, region.is_balloon, region.background)


def _spans(mask: np.ndarray, y: int, height: int) -> tuple[int, int] | None:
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
    if not allow_chars and len(word.strip(".,!?-\"'")) < MIN_HYPHEN_WORD:
        return None
    pieces = []
    rest = word
    syllable_cuts = 0
    while font.getlength(rest) > max_w and len(rest) > 1:
        cut = None
        if "-" in rest.strip("-"):
            for index in range(len(rest) - 2, 0, -1):
                left_letters = sum(char.isalnum() for char in rest[:index])
                if rest[index] == "-" and left_letters >= 2 and font.getlength(rest[:index + 1]) <= max_w:
                    cut = (rest[:index + 1], rest[index + 1:])
                    break
        elif _HYPH is not None and not (not allow_chars and MAX_WORD_HYPHENS is not None
                                        and syllable_cuts >= MAX_WORD_HYPHENS):
            syllable_cuts += 1
            for left, right in _HYPH.iterate(rest):
                if len(right.strip(".,!?-")) < 3 or len(left.strip("-")) < 3:
                    continue
                if SYLLABLE_RULE and left[-1:].isalpha() and left[-1].lower() not in "aeiou" and right[:1].lower() in "aeiou":
                    continue
                piece = left if left.endswith("-") else left + "-"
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
                    break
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
        if len(lines) < n_lines:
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
    if candidates:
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
    ys, xs = np.where(region.mask)
    font = _font(font_path, min_size)
    max_w = max(1, xs.max() - xs.min() + 1)
    lines, cur = [], ""
    for wd in text.split():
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
    """Render translations onto a cleaned page."""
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
            if typography and sizes:
                typography = {**typography, "font_size": max(sizes)}
        if not text:
            continue
        light = not sfx and (typography is None or typography["background"] >= 128)
        region = segmented.get(index) or balloon_region(gray, item["bbox"], light=light)
        jobs.append((index, item, typography, weight, font_path, text, region, sfx))
    if OWN_CELL:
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
    for member, head in merged.items():
        if head in reports:
            reports[member] = {**reports[head], "id": items[member].get("id"), "merged_into": items[head].get("id")}
            reports[member].pop("merged", None)
    return out, [reports[index] for index in sorted(reports)]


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
                "bbox": scale_box(text["bbox"], scale),
                "text": text["translation"],
                "typography": typography,
            })
        for effect in layout["onomatopoeia"]:
            if effect["translation"]:
                items.append({
                    "id": effect["id"],
                    "bbox": scale_box(effect["bbox"], scale),
                    "text": effect["translation"],
                    "typography": None,
                    "kind": "sfx",
                })
        image, page_report = typeset_page(Image.fromarray(gray), items, balloons=page_balloons)
        results.append((scale, np.array(image)))
        report.extend({**item, "page": layout["page_number"]} for item in page_report)
    return results, report
