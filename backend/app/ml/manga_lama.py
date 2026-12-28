from __future__ import annotations

import copy
import math
import os
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any, Iterable, Sequence

import cv2
import numpy as np
import torch

from app.ml.manga_pdf import model_scale, open_pdf, render_page_gray, scale_box

WEIGHTS_PATH = Path(os.getenv(
    "INPAINT_WEIGHTS_PATH", Path(__file__).resolve().parents[2] / "models" / "generator_fp16.safetensors"
))
LAMA_REPO = Path(os.getenv("LAMA_REPO", Path(__file__).resolve().parents[2] / "third_party" / "lama"))

FALLBACK_GENERATOR: dict[str, Any] = dict(
    kind="ffc_resnet", input_nc=4, output_nc=3, ngf=64, n_downsampling=3, n_blocks=18, add_out_act="sigmoid",
    init_conv_kwargs=dict(ratio_gin=0, ratio_gout=0, enable_lfu=False),
    downsample_conv_kwargs=dict(ratio_gin=0, ratio_gout=0, enable_lfu=False),
    resnet_conv_kwargs=dict(ratio_gin=0.75, ratio_gout=0.75, enable_lfu=False),
)

# Text in a bright balloon is erased glyph by glyph; elsewhere the whole box is erased.
# FURIGANA_PAD grows the box on the furigana side, TEXT_PAD on the others (x character size).
FURIGANA_PAD = 0.5
TEXT_PAD = 0.1
STROKE_INK = 160
STROKE_MIN_WHITE = 0.6
INPAINT_ONOMATOPOEIA = True

_colour_warned = False
_default_inpainter = None
_default_lock = Lock()


@dataclass
class Inpainter:
    """A loaded generator and the device it runs on (plus a CPU copy made on a GPU out-of-memory)."""

    model: torch.nn.Module
    device: torch.device
    cpu_model: torch.nn.Module | None = None


def dequantize_state(state: dict[str, torch.Tensor]) -> dict[str, torch.Tensor]:
    """fp32 / fp16 / int8 (with `<key>::scale`) state dict -> fp32 state dict."""
    out = {}
    for key, value in state.items():
        if key.endswith("::scale"):
            continue
        if value.dtype == torch.int8:
            scale = state[key + "::scale"].float()
            out[key] = value.float() * scale.view(-1, *([1] * (value.dim() - 1)))
        else:
            out[key] = value.float() if value.dtype.is_floating_point else value
    return out


def _generator_config(weights: Path, config: str | Path | None) -> dict[str, Any]:
    candidates = [Path(config)] if config else [weights.parent / "config.yaml", weights.parent.parent / "config.yaml"]
    for path in candidates:
        if path.is_file():
            from omegaconf import OmegaConf

            loaded = OmegaConf.load(path)
            if "generator" in loaded:
                return dict(OmegaConf.to_container(loaded.generator, resolve=True))
    return dict(FALLBACK_GENERATOR)


def load_inpainter(
    weights: str | Path,
    lama_repo: str | Path,
    config: str | Path | None = None,
    device: str | torch.device | None = None,
) -> Inpainter:
    """Build the generator from the LaMa repo and load the safetensors weights strictly."""
    weights = Path(weights)
    repo = str(Path(lama_repo).resolve())
    if repo not in sys.path:
        sys.path.insert(0, repo)
    from safetensors.torch import load_file
    from saicinpainting.training.modules import make_generator

    cfg = _generator_config(weights, config)
    model = make_generator(None, cfg.pop("kind"), **cfg)
    model.load_state_dict(dequantize_state(load_file(str(weights))), strict=True)
    target = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
    return Inpainter(model.float().to(target).eval(), target)


def get_inpainter() -> Inpainter:
    """The inpainter for WEIGHTS_PATH and LAMA_REPO, loaded once per process."""
    global _default_inpainter
    with _default_lock:
        if _default_inpainter is None:
            if not WEIGHTS_PATH.is_file() or not (LAMA_REPO / "saicinpainting").is_dir():
                raise FileNotFoundError(f"LaMa weights or repo missing: {WEIGHTS_PATH}, {LAMA_REPO}")
            _default_inpainter = load_inpainter(WEIGHTS_PATH, LAMA_REPO)
        return _default_inpainter


def boxes_to_mask(
    hw: Sequence[int],
    boxes_xyxy: Iterable[Sequence[float]],
    polygons: Iterable[Sequence[Sequence[float]]] | None = None,
) -> np.ndarray:
    """Binary HxW mask (True = remove) from xyxy boxes and optional polygons, clipped to the page."""
    height, width = int(hw[0]), int(hw[1])
    mask = np.zeros((height, width), np.uint8)
    for x1, y1, x2, y2 in boxes_xyxy:
        left, top = max(0, math.floor(x1)), max(0, math.floor(y1))
        right, bottom = min(width, math.ceil(x2)), min(height, math.ceil(y2))
        if right > left and bottom > top:
            mask[top:bottom, left:right] = 1
    for polygon in polygons or []:
        points = np.round(np.asarray(polygon, np.float64).reshape(-1, 2)).astype(np.int32)
        if len(points) >= 3:
            points[:, 0] = points[:, 0].clip(0, width - 1)
            points[:, 1] = points[:, 1].clip(0, height - 1)
            cv2.fillPoly(mask, [points], 1)
    return mask.astype(bool)


def _to_gray(page: np.ndarray) -> np.ndarray:
    global _colour_warned
    if page.ndim == 2:
        return page.astype(np.uint8, copy=False)
    if page.ndim == 3 and page.shape[2] == 1:
        return page[..., 0].astype(np.uint8, copy=False)
    if not _colour_warned:
        warnings.warn("LaMa was trained on grayscale manga only; colour pages are converted to grayscale.")
        _colour_warned = True
    code = cv2.COLOR_RGBA2GRAY if page.shape[2] == 4 else cv2.COLOR_RGB2GRAY
    return cv2.cvtColor(page.astype(np.uint8, copy=False), code)


def _run_crop_on(model: torch.nn.Module, device: torch.device, image: np.ndarray, mask: np.ndarray) -> np.ndarray:
    height, width = image.shape
    pad = ((0, (-height) % 8), (0, (-width) % 8))
    img = torch.from_numpy(np.pad(image, pad, mode="edge")).float().div(255)[None, None].repeat(1, 3, 1, 1)
    hole = torch.from_numpy(np.pad(mask, pad, mode="edge").astype(np.float32))[None, None]
    img, hole = img.to(device), hole.to(device)
    with torch.inference_mode():
        pred = model(torch.cat([img * (1 - hole), hole], 1))
        composite = hole * pred + (1 - hole) * img
    return composite[0, 0, :height, :width].mul(255).round().clamp(0, 255).byte().cpu().numpy()


def run_crop(inpainter: Inpainter, image: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Inpaint one grayscale crop; returns the uint8 composite of the same size."""
    try:
        return _run_crop_on(inpainter.model, inpainter.device, image, mask)
    except torch.cuda.OutOfMemoryError:
        if inpainter.device.type != "cuda":
            raise
        torch.cuda.empty_cache()
        if inpainter.cpu_model is None:
            inpainter.cpu_model = copy.deepcopy(inpainter.model).cpu()
        return _run_crop_on(inpainter.cpu_model, torch.device("cpu"), image, mask)


def _span(low: int, high: int, context: int, min_size: int, limit: int) -> tuple[int, int]:
    start, end = low - context, high + context
    if end - start < min_size:
        extra = min_size - (end - start)
        start, end = start - extra // 2, end + extra - extra // 2
    if start < 0:
        start, end = 0, end - start
    if end > limit:
        start, end = start - (end - limit), limit
    return max(start, 0), end


def _regions(holes: np.ndarray, merge: int, max_side: int) -> list[tuple[np.ndarray, tuple[int, int, int, int]]]:
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (merge + 1, merge + 1)) if merge > 0 else None
    grouped = cv2.dilate(holes.astype(np.uint8), kernel) if kernel is not None else holes.astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(grouped, connectivity=8)
    tiles = []
    for label in sorted(range(1, count), key=lambda i: (stats[i, cv2.CC_STAT_TOP], stats[i, cv2.CC_STAT_LEFT])):
        ys, xs = np.nonzero(holes & (labels == label))
        if len(ys) == 0:
            continue
        x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
        cols = np.linspace(x0, x1, math.ceil((x1 - x0) / max_side) + 1).round().astype(int)
        rows = np.linspace(y0, y1, math.ceil((y1 - y0) / max_side) + 1).round().astype(int)
        for top, bottom in zip(rows[:-1], rows[1:]):
            for left, right in zip(cols[:-1], cols[1:]):
                inside = (ys >= top) & (ys < bottom) & (xs >= left) & (xs < right)
                if inside.any():
                    tiles.append(((ys[inside], xs[inside]), (left, top, right, bottom)))
    return tiles


def inpaint_page(
    inpainter: Inpainter,
    page: np.ndarray,
    mask: np.ndarray,
    dilate: int = 4,
    context: int = 96,
    min_size: int = 256,
    max_side: int = 1024,
    merge: int = 32,
) -> np.ndarray:
    """Remove the masked pixels of a page; returns an HxW uint8 grayscale page of the same size."""
    out = _to_gray(page).copy()
    mask = np.asarray(mask, bool)
    if mask.shape != out.shape:
        raise ValueError(f"mask shape {mask.shape} does not match page shape {out.shape}")
    if not mask.any():
        return out
    if dilate > 0:
        ellipse = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * dilate + 1, 2 * dilate + 1))
        holes = cv2.dilate(mask.astype(np.uint8), ellipse) > 0
    else:
        holes = mask.copy()

    height, width = out.shape
    pending = holes.copy()
    for (ys, xs), (left, top, right, bottom) in _regions(holes, merge, max_side):
        x0, x1 = _span(left, right, context, min_size, width)
        y0, y1 = _span(top, bottom, context, min_size, height)
        crop_holes = pending[y0:y1, x0:x1]
        result = run_crop(inpainter, out[y0:y1, x0:x1], crop_holes)
        out[ys, xs] = result[ys - y0, xs - x0]
        pending[ys, xs] = False
    return out


def _erase_box(item, scale):
    x0, y0, x1, y1 = scale_box(item["bbox"], scale)
    typography = item.get("typography")
    if not typography:
        return [x0, y0, x1, y1]
    size = typography["font_size"] * scale
    near, far = TEXT_PAD * size, FURIGANA_PAD * size
    if typography["orientation"] == "vertical":
        return [x0 - near, y0 - near, x1 + far, y1 + near]
    return [x0 - near, y0 - far, x1 + near, y1 + near]


def _stroke_mask(gray, box, text_box, typography):
    """Glyph pixels of a text in a bright balloon, or None to erase the whole box."""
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
    # keep small marks centred in the box (dakuten, furigana) even if they stick out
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
    """Erase every translated text; untranslated ones keep their Japanese original.

    Returns one (scale, cleaned grayscale page) per page, or None for pages with nothing to erase.
    """
    cleaned = []
    with open_pdf(pdf_bytes) as source:
        for page, layout in zip(source, pages):
            items = [text for text in layout["texts"] if text["translation"]]
            captions = [effect for effect in layout["onomatopoeia"] if effect["translation"]]
            if INPAINT_ONOMATOPOEIA:
                items += captions
            if not (items or captions):
                cleaned.append(None)
                continue
            scale = model_scale(page)
            gray = render_page_gray(page, scale)
            strokes = np.zeros(gray.shape, bool)
            boxes = []
            for item in items:
                box = _erase_box(item, scale)
                typography = item.get("typography")
                if typography:
                    typography = {**typography, "font_size": typography["font_size"] * scale}
                glyphs = _stroke_mask(gray, box, scale_box(item["bbox"], scale), typography)
                if glyphs is None:
                    boxes.append(box)
                else:
                    strokes |= glyphs
            mask = boxes_to_mask(gray.shape[:2], boxes) | strokes
            cleaned.append((scale, inpaint_page(get_inpainter(), gray, mask) if mask.any() else gray))
    return cleaned
