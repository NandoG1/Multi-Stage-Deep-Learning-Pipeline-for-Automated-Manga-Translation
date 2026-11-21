"""Panel tagging with the fine-tuned WD EVA02 tagger exported by manga-tagger.ipynb."""
import json
import os
from pathlib import Path
from threading import Lock

import numpy as np
import torch
from PIL import Image

MODEL_PATH = os.getenv(
    "TAGGER_MODEL_PATH",
    str(Path(__file__).resolve().parents[2] / "models" / "tagger_fp16.safetensors"),
)
BASE_MODEL = "SmilingWolf/wd-eva02-large-tagger-v3"
TOP_K = 10
MIN_CONF = 0.3
BATCH_SIZE = 8

_model = None
_load_lock = Lock()
_infer_lock = Lock()


def load_model():
    """Load the tagger and its preprocessing settings once per process."""
    global _model
    with _load_lock:
        if _model is None:
            import timm
            from safetensors import safe_open
            from safetensors.torch import load_file

            if not Path(MODEL_PATH).is_file():
                raise FileNotFoundError(f"Tagger model not found at {MODEL_PATH}")
            with safe_open(MODEL_PATH, "pt") as file:
                meta = file.metadata() or {}
            tags = json.loads(meta["tags"])
            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            net = timm.create_model(f"hf-hub:{BASE_MODEL}", pretrained=False, num_classes=len(tags))
            net.load_state_dict(load_file(MODEL_PATH))
            net = net.to(device).eval()
            if device.type == "cuda":
                # the weights are stored in fp16 and inference runs under fp16 autocast;
                # fp16 weights take 0.6 instead of 1.2 GB (probabilities change by <= 0.0035,
                # same top-20 tags on 18 test crops), which leaves room for the local LLM
                net = net.half()
            _model = {
                "net": net,
                "device": device,
                "tags": [tag.replace("_", " ") for tag in tags],
                "mean": np.array(json.loads(meta.get("mean", "[0.5, 0.5, 0.5]")), np.float32),
                "std": np.array(json.loads(meta.get("std", "[0.5, 0.5, 0.5]")), np.float32),
                "size": int(meta.get("img_size", 448)),
                "bgr": meta.get("bgr", "True").lower() == "true",
            }
        return _model


def _to_rgb(image):
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        image = image.convert("RGBA")
        canvas = Image.new("RGB", image.size, (255, 255, 255))
        canvas.paste(image, mask=image.getchannel("A"))
        return canvas
    return image.convert("RGB")


def preprocess(image, model):
    """PIL image -> normalised CHW float array as the tagger was trained."""
    image = _to_rgb(image)
    width, height = image.size
    side = max(width, height)
    canvas = Image.new("RGB", (side, side), (255, 255, 255))
    canvas.paste(image, ((side - width) // 2, (side - height) // 2))
    canvas = canvas.resize((model["size"], model["size"]), Image.Resampling.BICUBIC)
    x = (np.asarray(canvas, np.float32) / 255.0 - model["mean"]) / model["std"]
    x = x.transpose(2, 0, 1)
    return x[::-1] if model["bgr"] else x


def _forward(net, x, device):
    with torch.autocast("cuda", dtype=torch.float16, enabled=device.type == "cuda"):
        return torch.sigmoid(net(x).float()).cpu().numpy()


def predict_probs(images, batch_size=BATCH_SIZE):
    """Raw sigmoid probabilities, shape (len(images), number of tags); a batch that runs out of GPU memory is redone image by image."""
    if not images:
        return np.empty((0, 0), np.float32)
    model = load_model()
    net, device = model["net"], model["device"]
    chunks = []
    with _infer_lock, torch.inference_mode():
        if next(net.parameters()).device != device:  # moved to the CPU by offload()
            net.to(device)
        for start in range(0, len(images), batch_size):
            batch = np.stack([preprocess(image, model) for image in images[start:start + batch_size]])
            x = torch.from_numpy(batch).to(device)
            try:
                chunks.append(_forward(net, x, device))
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                chunks.extend(_forward(net, x[index:index + 1], device) for index in range(len(x)))
    return np.concatenate(chunks)


def offload():
    """Move the tagger to the CPU until predict_probs needs it again.

    On the 4 GB GPU every model of the pipeline plus the local translation LLM
    came to just over the card, and Windows then spills VRAM to system memory,
    which made translation several times slower; the tagger is not needed again
    in a request once the LLM runs.
    """
    with _infer_lock:
        if _model is not None and _model["device"].type == "cuda":
            _model["net"].to("cpu")
            torch.cuda.empty_cache()


def tag_panels(images, top_k=TOP_K, min_conf=MIN_CONF, batch_size=BATCH_SIZE):
    """Top-k tags above min_conf for already-cropped images, ordered by confidence."""
    probs = predict_probs(images, batch_size)
    if len(probs) == 0:
        return []
    tags = load_model()["tags"]
    return [
        [tags[index] for index in np.argsort(-row)[:top_k] if row[index] > min_conf]
        for row in probs
    ]


def crop_panels(page_image, boxes):
    """Crop (x1, y1, x2, y2) boxes clamped to the image; None for empty boxes."""
    crops = []
    for x1, y1, x2, y2 in boxes:
        left, top = max(0, round(x1)), max(0, round(y1))
        right, bottom = min(page_image.width, round(x2)), min(page_image.height, round(y2))
        crops.append(page_image.crop((left, top, right, bottom)) if right > left and bottom > top else None)
    return crops


def tag_page(page_image, boxes, top_k=TOP_K, min_conf=MIN_CONF, batch_size=BATCH_SIZE):
    """One tag list per box, in the same order; [] for empty or degenerate boxes."""
    crops = crop_panels(page_image, boxes)
    valid = [index for index, crop in enumerate(crops) if crop is not None]
    result = [[] for _ in boxes]
    tagged = tag_panels([crops[index] for index in valid], top_k, min_conf, batch_size)
    for index, tags in zip(valid, tagged):
        result[index] = tags
    return result
