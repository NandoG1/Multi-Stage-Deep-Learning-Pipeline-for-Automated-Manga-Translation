"""Text rendering and automated typesetting (Bab 3.2.10 / 4.2.8).

Ported from the research repo (typeset/layout.py and typeset/typesetter.py):
1. balloon_region: on the CLEANED page, the bright component around the text
   box (flood fill in a window around it) is the balloon interior. If it leaks
   to the window edge (open balloon or text on artwork) the box itself is used,
   widened for narrow vertical boxes. The region is eroded by a margin so text
   does not touch the balloon outline.
2. fit_text: the LARGEST font size (binary search) at which all text fits. Each
   line is as wide as the balloon is at that height (oval balloon -> middle
   lines wider), and words that are too long are hyphenated with Indonesian
   rules (pyphen, id_ID).
3. render: draws the lines. Added on top of the research version, the
   typography analysis of the original text (app/ml/typography.py) chooses the
   font weight (Comic Neue Regular / Bold), caps the font size at the size of
   the original characters, and gives the text colour. Outline rules:
   inside a bright balloon no outline; on artwork or a dark background an
   outline in the opposite colour so the text stays readable.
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
# HYPHEN_PENALTY px per hyphen ("Sawatari" over "Sa-wa-tari").
MIN_HYPHEN_WORD = 7
HYPHEN_PENALTY = 3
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
    while font.getlength(rest) > max_w and len(rest) > 1:
        cut = None
        if "-" in rest.strip("-"):  # "Shin-chan": break only at its own hyphens, never "S-|sangat"
            for index in range(len(rest) - 2, 0, -1):
                left_letters = sum(char.isalnum() for char in rest[:index])
                if rest[index] == "-" and left_letters >= 2 and font.getlength(rest[:index + 1]) <= max_w:
                    cut = (rest[:index + 1], rest[index + 1:])
                    break
        elif _HYPH is not None:
            for left, right in _HYPH.iterate(rest):
                if len(right.strip(".,!?-")) < 3 or len(left.strip("-")) < 3:  # no "Wa-" / "n..." splits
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


def _try_layout(text: str, region: Region, font, size: int, line_spacing: float, hyphenate: bool) -> Layout | None:
    words = text.split()
    lh = int(size * line_spacing)
    ys, xs = np.where(region.mask)
    top, bottom = ys.min(), ys.max() + 1
    cy = int(ys.mean())
    n_lines = 1
    for _ in range(4):  # the number of lines moves the block vertically, so repeat until stable
        y = max(top, min(cy - n_lines * lh // 2, bottom - n_lines * lh))
        lines = []
        hyphens = 0
        queue = list(words)
        while queue:
            span = _spans(region.mask, y, lh)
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
                    parts = _split_word(queue.pop(0), font, max_w, allow_chars=False)
                    if parts is None:
                        return None
                    hyphens += len(parts) - 1
                    cur = parts[0]
                    queue[:0] = parts[1:]
                    break
                else:
                    break
            if font.getlength(cur) > max_w:
                return None
            lines.append((cur, span, y))
            y += lh
        if len(lines) == n_lines:
            break
        n_lines = len(lines)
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
        return max(candidates, key=lambda layout: layout.font_size - HYPHEN_PENALTY * layout.hyphens)
    # does not fit even at the minimum size: lay out over the region's width and mark as overflow
    ys, xs = np.where(region.mask)
    font = _font(font_path, min_size)
    max_w = max(1, xs.max() - xs.min() + 1)
    lines, cur = [], ""
    for wd in text.split():
        for part in (_split_word(wd, font, max_w) if hyphenate else [wd]):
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


def typeset_page(image: Image.Image, items: list[dict]) -> tuple[Image.Image, list[dict]]:
    """Render translations onto a cleaned page.

    items: {"id", "bbox": [x0, y0, x1, y1] in image pixels, "text": str,
            "typography": analyze_text() result in image pixels, or None,
            "kind": "sfx" for a sound effect (display font, placed last, skipped
            when dialogue already covers its box), otherwise dialogue}.
    Returns the rendered image (same mode as the input) and a report per item.
    """
    gray = np.array(image.convert("L"))
    out = image.copy()
    draw = ImageDraw.Draw(out)
    occupied = np.zeros(gray.shape, bool)

    jobs = []
    for index, item in enumerate(items):
        typography = item.get("typography")
        sfx = item.get("kind") == "sfx"
        if sfx:
            weight, font_path = "display", str(SFX_FONT)
            text = renderable(item["text"].upper(), font_path)
        else:
            weight = typography["font_weight"] if typography else DEFAULT_WEIGHT
            font_path = str(FONTS.get(weight, FONTS[DEFAULT_WEIGHT]))
            text = renderable(item["text"].upper() if UPPERCASE else item["text"], font_path)
        if not text:
            continue
        light = not sfx and (typography is None or typography["background"] >= 128)
        region = balloon_region(gray, item["bbox"], light=light)
        jobs.append((index, item, typography, weight, font_path, text, region, sfx))
    # balloons first: their area is the most certain, other texts give way to
    # them, and sound effects give way to all dialogue
    jobs.sort(key=lambda job: (job[7], not job[6].is_balloon, job[0]))

    reports = {}
    for index, item, typography, weight, font_path, text, region, sfx in jobs:
        max_size = MAX_SIZE
        if sfx:
            x0, y0, x1, y1 = item["bbox"]
            max_size = int(np.clip(round(SFX_SIZE * min(x1 - x0, y1 - y0)), MIN_SIZE, SFX_MAX_SIZE))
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
        reports[index] = {"id": item.get("id"), "kind": "sfx" if sfx else "text",
                          "font_size": layout.font_size, "max_size": max_size,
                          "font_weight": weight, "fits": layout.fits, "lines": len(layout.lines),
                          "in_balloon": region.is_balloon, "fill": fill if isinstance(fill, int) else fill[0]}
    return out, [reports[index] for index in sorted(reports)]
