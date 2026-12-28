import os
import re
import unicodedata
from pathlib import Path
from threading import Lock

import numpy as np
from PIL import Image

from app.ml.manga_pdf import model_scale, open_pdf, render_page, scale_box

MODEL_DIR = Path(os.getenv("OCR_MODEL_DIR", Path(__file__).resolve().parents[2] / "models"))
ENCODER_PATH = MODEL_DIR / "encoder_model_quantized.onnx"
DECODER_PATH = MODEL_DIR / "decoder_model_quantized.onnx"
BASE_MODEL = "kha-white/manga-ocr-base"
IMAGE_SIZE = 224
NUM_BEAMS = 2
MAX_LENGTH = 300
LENGTH_PENALTY = 2.0
NO_REPEAT_NGRAM_SIZE = 3
CROP_PAD = 10
BATCH_SIZE = 16
CPU_THREADS = 4
# INT8 ops are not supported by the CUDA provider, so the OCR always runs on the CPU.
PROVIDERS = ["CPUExecutionProvider"]
TRANSLATE_ONOMATOPOEIA = True
# Below these thresholds a detected sound effect is often dialogue or a wrong reading.
SFX_MIN_DETECTION = 0.5
SFX_MIN_CONFIDENCE = 0.8
SPECIAL_TOKENS = {"[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]"}

_model = None
_load_lock = Lock()
_DOTS = re.compile(r"[・.]{2,}")


def load_model():
    global _model
    with _load_lock:
        if _model is None:
            import onnxruntime as ort
            from huggingface_hub import hf_hub_download

            for path in (ENCODER_PATH, DECODER_PATH):
                if not path.is_file():
                    raise FileNotFoundError(f"OCR model not found at {path}")
            vocab = Path(hf_hub_download(BASE_MODEL, "vocab.txt")).read_text(encoding="utf-8").splitlines()
            options = ort.SessionOptions()
            options.intra_op_num_threads = CPU_THREADS
            options.add_session_config_entry("session.intra_op.allow_spinning", "0")
            _model = {
                "encoder": ort.InferenceSession(str(ENCODER_PATH), options, providers=PROVIDERS),
                "decoder": ort.InferenceSession(str(DECODER_PATH), options, providers=PROVIDERS),
                "vocab": vocab,
                "start_id": vocab.index("[CLS]"),
                "eos_id": vocab.index("[SEP]"),
            }
        return _model


def preprocess(image):
    """Crop -> normalised CHW array, as ViTImageProcessor did during fine-tuning."""
    image = image.convert("L").convert("RGB").resize((IMAGE_SIZE, IMAGE_SIZE), Image.Resampling.BILINEAR)
    x = (np.asarray(image, np.float32) / 255.0 - 0.5) / 0.5
    return x.transpose(2, 0, 1)


_SOUND_EFFECT = re.compile(r"^[ぁ-ゖァ-ヺー〜～~ー!?！？.．・…っッ゛゜]+$")
_SOUND_EFFECT_MARKS = re.compile(r"[!?！？.．・…~〜～ー]")


def plausible_sound_effect(text):
    """True for a short kana reading, as hand-drawn sound effects are."""
    text = "".join(unicodedata.normalize("NFKC", text).split())
    core = _SOUND_EFFECT_MARKS.sub("", text)
    return bool(core) and len(core) <= 6 and bool(_SOUND_EFFECT.match(text))


def postprocess(text):
    """Same display form as manga-ocr: NFKC, no spaces, uniform dots, full-width ASCII."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(text.split()).replace("…", "...")
    text = _DOTS.sub(lambda match: "." * (match.end() - match.start()), text)
    return "".join(chr(ord(char) + 0xFEE0) if "!" <= char <= "~" else char for char in text)


def _log_softmax(x):
    x = x - x.max(-1, keepdims=True)
    return x - np.log(np.exp(x).sum(-1, keepdims=True))


def _repeated_ngram_tokens(tokens):
    size = NO_REPEAT_NGRAM_SIZE
    if len(tokens) + 1 < size:
        return []
    prefix = tokens[len(tokens) - size + 1:]
    return [
        tokens[start + size - 1]
        for start in range(len(tokens) - size + 1)
        if tokens[start:start + size - 1] == prefix
    ]


def _beam_search(model, hidden):
    beams, finished = [([model["start_id"]], 0.0)], []
    for _ in range(MAX_LENGTH - 1):
        logits = model["decoder"].run(None, {
            "input_ids": np.array([tokens for tokens, _ in beams], np.int64),
            "encoder_hidden_states": np.repeat(hidden, len(beams), axis=0),
        })[0][:, -1]
        candidates = []
        for (tokens, score), row in zip(beams, _log_softmax(logits)):
            row[_repeated_ngram_tokens(tokens)] = -np.inf
            for token in np.argsort(-row)[:2 * NUM_BEAMS]:
                candidates.append((score + float(row[token]), tokens + [int(token)]))
        candidates.sort(key=lambda candidate: -candidate[0])

        beams = []
        for rank, (score, tokens) in enumerate(candidates[:2 * NUM_BEAMS]):
            if tokens[-1] == model["eos_id"]:
                if rank < NUM_BEAMS:
                    generated = len(tokens) - 1
                    finished.append((score / max(generated - 1, 1) ** LENGTH_PENALTY, tokens[:-1], score, generated))
            else:
                beams.append((tokens, score))
            if len(beams) == NUM_BEAMS:
                break
        if len(finished) >= NUM_BEAMS:
            break
    else:
        finished += [(score / max(len(tokens) - 1, 1) ** LENGTH_PENALTY, tokens, score, len(tokens) - 1)
                     for tokens, score in beams]
    _, tokens, score, generated = max(finished, key=lambda hypothesis: hypothesis[0])
    return tokens, float(np.exp(score / max(generated, 1)))


def _decode(model, tokens):
    pieces = [model["vocab"][token] for token in tokens]
    return "".join(piece.removeprefix("##") for piece in pieces if piece not in SPECIAL_TOKENS)


def read_texts(images, batch_size=BATCH_SIZE, with_confidence=False):
    """Japanese text of each tightly cropped text region."""
    if not images:
        return []
    model = load_model()
    results = []
    for start in range(0, len(images), batch_size):
        pixels = np.stack([preprocess(image) for image in images[start:start + batch_size]])
        hidden = model["encoder"].run(None, {"pixel_values": pixels})[0]
        for row in hidden:
            tokens, confidence = _beam_search(model, row[None])
            text = postprocess(_decode(model, tokens))
            results.append((text, confidence) if with_confidence else text)
    return results


def crop_texts(page_image, boxes, pad=CROP_PAD):
    """Crop (x1, y1, x2, y2) boxes with padding, clamped to the image; None for empty boxes."""
    crops = []
    for x1, y1, x2, y2 in boxes:
        left, top = max(0, int(x1) - pad), max(0, int(y1) - pad)
        right, bottom = min(page_image.width, int(x2) + pad), min(page_image.height, int(y2) + pad)
        valid = x2 > x1 and y2 > y1 and right > left and bottom > top
        crops.append(page_image.crop((left, top, right, bottom)) if valid else None)
    return crops


def read_page(page_image, boxes, pad=CROP_PAD, batch_size=BATCH_SIZE, with_confidence=False):
    """One text (or (text, confidence)) per box, in the same order; "" for empty or degenerate boxes."""
    crops = crop_texts(page_image, boxes, pad)
    valid = [index for index, crop in enumerate(crops) if crop is not None]
    result = [("", 0.0) if with_confidence else "" for _ in boxes]
    read = read_texts([crops[index] for index in valid], batch_size, with_confidence)
    for index, text in zip(valid, read):
        result[index] = text
    return result


def read_page_texts(pdf_bytes, pages):
    """Fill `ja` of every text, and of the sound effects the OCR reads reliably."""
    with open_pdf(pdf_bytes) as document:
        for page, layout in zip(document, pages):
            texts = layout["texts"]
            effects = [
                effect for effect in layout["onomatopoeia"]
                if TRANSLATE_ONOMATOPOEIA and effect["confidence"] >= SFX_MIN_DETECTION
            ]
            if not (texts or effects):
                continue
            scale = model_scale(page)
            image = render_page(page, scale)
            for text, ja in zip(texts, read_page(image, [scale_box(text["bbox"], scale) for text in texts])):
                text["ja"] = ja
            readings = read_page(
                image, [scale_box(effect["bbox"], scale) for effect in effects], pad=0, with_confidence=True)
            for effect, (reading, confidence) in zip(effects, readings):
                effect["ocr"] = {"text": reading, "confidence": round(confidence, 3)}
                accepted = confidence >= SFX_MIN_CONFIDENCE and plausible_sound_effect(reading)
                effect["ja"] = reading if accepted else None
    return pages
