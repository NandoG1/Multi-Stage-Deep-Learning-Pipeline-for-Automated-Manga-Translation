"""Context-aware JA->ID manga translation with Qwen3.5.

Prompt, output format and the per-line fallback are ported from the research
repo (llm/format.py and llm/translator.py) so a LoRA adapter fine-tuned there
can be plugged in through LLM_ADAPTER without code changes.

A page record (built by build_llm_pages in app/routes/manga.py):
    {"page_id": "page_001", "page": 1,
     "panels": {"p1": {"tags": [...], "scene": {...}}},
     "characters": {"A": {"gender": "female", "emotions": ["anger"]}},
     "lines": [{"id": "t01", "src_id": "text-0", "panel": "p1", "speaker": "A", "ja": "..."}]}

Output of the model: one line per ID, "[t01] terjemahan".

Backends: the local Qwen model (default), or any OpenAI-compatible chat API
when LLM_API_BASE_URL is set, e.g. Gemini for testing:
    LLM_API_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
    LLM_API_MODEL=gemini-3-flash-preview
    LLM_API_KEY=<key>   (put it in backend/.env.local, which git ignores)
"""
import json
import os
import re
import time
import urllib.error
import urllib.request
from threading import Lock

import torch

API_BASE_URL = os.getenv("LLM_API_BASE_URL") or None
API_MODEL = os.getenv("LLM_API_MODEL", "")
API_KEY = os.getenv("LLM_API_KEY", "")
# Large enough for thinking models, whose reasoning counts against this limit.
API_MAX_TOKENS = int(os.getenv("LLM_API_MAX_TOKENS", "8192"))
# Optional; unset keeps the provider default (Gemini 3 recommends its default temperature).
API_TEMPERATURE = os.getenv("LLM_API_TEMPERATURE")
API_REASONING_EFFORT = os.getenv("LLM_API_REASONING_EFFORT")
# Optional JSON merged into every request body, for a self-hosted Qwen behind vLLM:
# {"chat_template_kwargs": {"enable_thinking": false}, "temperature": 0, "repetition_penalty": 1.05}
# (no thinking, and the greedy decoding the fine-tuned models were evaluated with).
API_EXTRA_BODY = json.loads(os.getenv("LLM_API_EXTRA_BODY") or "{}")
# With LLM_API_TOKEN_BUDGET=1 an API call gets the same output budget as the local model
# (64 + 48 tokens per line) instead of LLM_API_MAX_TOKENS, so a looping answer ends early.
# Leave it off for thinking models (Gemini), whose reasoning counts against the limit.
API_TOKEN_BUDGET = os.getenv("LLM_API_TOKEN_BUDGET") == "1"
API_TIMEOUT = 180

MODEL_NAME = os.getenv("LLM_MODEL", "Qwen/Qwen3.5-2B")
# LoRA adapter fine-tuned on teacher translations (bab4_hasil/llm), e.g.
# LLM_ADAPTER=models/qwen35_2b_manga_lora; a relative path is taken from the backend folder.
ADAPTER_PATH = os.getenv("LLM_ADAPTER") or None
if ADAPTER_PATH and not os.path.isabs(ADAPTER_PATH):
    ADAPTER_PATH = os.path.join(os.path.dirname(__file__), "..", "..", ADAPTER_PATH)
LEVEL = os.getenv("LLM_LEVEL", "full")
MAX_LINES_PER_CALL = 30
# 4-bit NF4 weights on CUDA (needs bitsandbytes), as planned for the 4 GB GPU.
LOAD_4BIT = True

# Panel tags from the WD tagger are added to the "full" prompt as scene hints.
# The research format only renders MangaUB scene labels, so a model
# fine-tuned there has not seen these tags; set to False to match it exactly.
INCLUDE_PANEL_TAGS = True
STYLE_TAGS = {
    "monochrome", "greyscale", "comic", "border", "black border", "white border",
    "speech bubble", "4koma", "manga", "translated", "english text",
}

LEVELS = ["line", "page", "speaker", "full"]

# Speaker of a sound-effect line; the prompt then asks for an Indonesian
# onomatopoeia instead of a sentence.
SFX_SPEAKER = "SFX"
# Without examples the model turned mimetic words (gitaigo, a state or a
# movement) into sounds; the examples are not from the test pages.
SFX_INSTRUCTION = ("Baris dengan penanda SFX adalah efek suara yang digambar di halaman: terjemahkan menjadi "
                   "satu atau dua kata bahasa Indonesia yang singkat dan ekspresif, bukan kalimat, tanpa tanda "
                   "bintang atau tanda kutip. Bunyi menjadi tiruan bunyi (ドン → Duar, ガタッ → Brak), sedangkan "
                   "keadaan atau gerakan menjadi kata keadaan singkat (ドキッ → Deg, ニコッ → Senyum, "
                   "シーン → Hening).")
# The model still sometimes marks a sound effect as an action (*Jreng*); the
# sound effect is drawn as artwork, so such marks are removed.
_SFX_MARKS_RE = re.compile(r"[*_\"“”'‘’「」『』()\[\]]")

SYSTEM_PROMPT = (
    "Kamu adalah penerjemah manga profesional dari bahasa Jepang ke bahasa Indonesia. "
    "Terjemahkan setiap baris menjadi bahasa Indonesia yang natural dan sesuai karakter: perhatikan siapa "
    "yang berbicara, emosinya, dan situasi adegan. Jaga konsistensi kata ganti dan gaya bicara tiap karakter "
    "dalam satu halaman. Onomatope dan seruan boleh diadaptasi. Keluarkan TEPAT satu baris untuk setiap ID, "
    "dengan format `[ID] terjemahan`, dalam urutan yang sama, tanpa penjelasan tambahan."
)

# With the research prompt alone the local base model (no adapter) copies
# the Japanese back. Until a fine-tuned adapter is loaded, an explicit
# instruction and one example are added; with an adapter, or with an API
# model, the prompt is exactly the research one.
BASE_MODEL_EXAMPLE = (
    "\n\nContoh:\nDialog dalam urutan baca:\n"
    "[t01] (panel 1, A) 待って！どこへ行くの？\n"
    "[t02] (panel 1, B) 家に帰るよ．．．\n"
    "Jawaban:\n[t01] Tunggu! Kamu mau ke mana?\n[t02] Aku mau pulang..."
)
BASE_MODEL_INSTRUCTION = (
    "\n\nTerjemahkan semua baris di atas ke bahasa Indonesia. Jawab hanya dengan satu baris "
    "`[ID] terjemahan` untuk setiap ID. Jangan menyalin teks Jepang dan jangan menulis label panel atau pembicara."
)

SCENE_ID = {"Indoors": "dalam ruangan", "Outdoors": "luar ruangan", "Day": "siang", "Night": "malam",
            "Sunny": "cerah", "Rainy": "hujan", "Snowy": "bersalju"}
EMOTION_ID = {"anger": "marah", "disgust": "jijik", "fear": "takut", "joy": "senang", "neutral": "netral",
              "sadness": "sedih", "surprise": "terkejut"}
GENDER_ID = {"female": "perempuan", "male": "laki-laki"}

_LINE_RE = re.compile(r"^\s*\[([A-Za-z0-9_]+)\]\s?(.*)$")
# A page-level answer line is re-translated on its own when it still contains kana or kanji
# (the base model sometimes copies the Japanese back) or is much longer than its source
# (a small model can loop on one token: "Chochocho..." for ちょちょっ).
_JAPANESE_RE = re.compile(r"[぀-ヿ㐀-鿿]")
RUNAWAY_FACTOR, RUNAWAY_SLACK = 6, 40
_ECHO_RE = re.compile(r"^([(\[](?i:panel)[^)\]]*[)\]]\s*|[A-Z]{1,2}\s*[:：]\s+)")

_model = None
_load_lock = Lock()
_generate_lock = Lock()


class TranslationError(RuntimeError):
    """The translation backend could not produce an answer.

    `daily_quota` is set when the API's daily quota is used up, so callers
    can stop calling it for the rest of the request.
    """

    def __init__(self, message, daily_quota=False):
        super().__init__(message)
        self.daily_quota = daily_quota


def _panel_no(panel):
    if not panel:
        return "-"
    return panel[1:] if panel.startswith("p") else panel


def _panel_sort_key(item):
    return int(re.sub(r"\D", "", item[0]) or 0)


def render_user(page, level):
    if level not in LEVELS:
        raise ValueError(level)
    out = []
    if level == "full":
        chars = []
        for cid, c in sorted(page.get("characters", {}).items()):
            parts = []
            if c.get("gender") in GENDER_ID:
                parts.append(GENDER_ID[c["gender"]])
            emos = [EMOTION_ID[e] for e in c.get("emotions", []) if e in EMOTION_ID]
            if emos:
                parts.append("emosi: " + ", ".join(emos))
            if parts:
                chars.append(f"- {cid}: " + "; ".join(parts))
        panels = []
        for pid, p in sorted(page.get("panels", {}).items(), key=_panel_sort_key):
            scene = [SCENE_ID[v] for k in ("location", "time", "weather")
                     if (v := p.get("scene", {}).get(k)) in SCENE_ID]
            if INCLUDE_PANEL_TAGS:
                scene += [tag for tag in p.get("tags", []) if tag not in STYLE_TAGS]
            if scene:
                panels.append(f"- panel {_panel_no(pid)}: " + ", ".join(scene))
        if chars:
            out += ["Karakter:", *chars]
        if panels:
            out += ["Adegan:", *panels]
        if chars or panels:
            out.append("")
    if level == "line":
        out.append("Terjemahkan baris berikut.")
    else:
        out.append("Dialog dalam urutan baca:")
    for ln in page["lines"]:
        if level in ("speaker", "full"):
            out.append(f"[{ln['id']}] (panel {_panel_no(ln.get('panel'))}, {ln.get('speaker') or '?'}) {ln['ja']}")
        elif ln.get("speaker") == SFX_SPEAKER:
            out.append(f"[{ln['id']}] ({SFX_SPEAKER}) {ln['ja']}")
        else:
            out.append(f"[{ln['id']}] {ln['ja']}")
    if any(ln.get("speaker") == SFX_SPEAKER for ln in page["lines"]):
        out += ["", SFX_INSTRUCTION]
    return "\n".join(out)


def messages(page, level):
    system, user = SYSTEM_PROMPT, render_user(page, level)
    if ADAPTER_PATH is None and API_BASE_URL is None:
        system += BASE_MODEL_EXAMPLE
        user += BASE_MODEL_INSTRUCTION
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _norm_id(raw, wanted):
    if raw in wanted:
        return raw
    digits = re.sub(r"^[tT]", "", raw)
    if digits.isdigit():  # small models often write [01] / [1] / [t1] instead of [t01]
        candidate = f"t{int(digits):02d}"
        return candidate if candidate in wanted else None
    return None


def parse_output(text, ids):
    """Read '[ID] translation' lines; IDs that do not appear are missing from the result."""
    wanted, out = set(ids), {}
    for line in text.splitlines():
        match = _LINE_RE.match(line)
        if not match:
            continue
        key = _norm_id(match.group(1), wanted)
        if key and key not in out:
            out[key] = _ECHO_RE.sub("", match.group(2).strip(), count=1).strip()
    return out


def single_line_pages(page):
    return [{**page, "lines": [ln], "characters": {}, "panels": {}} for ln in page["lines"]]


def load_model():
    """Load the tokenizer and model (plus optional LoRA adapter) once per process."""
    global _model
    with _load_lock:
        if _model is None:
            import importlib.util
            from transformers import AutoModelForCausalLM, AutoTokenizer

            # On the GPU only the 4-bit model fits next to the other stages
            # (4 GB card); without bitsandbytes the model stays on the CPU.
            cuda = (torch.cuda.is_available() and LOAD_4BIT
                    and importlib.util.find_spec("bitsandbytes") is not None)
            kwargs = {"dtype": torch.bfloat16 if cuda else torch.float32}
            if cuda:
                from transformers import BitsAndBytesConfig
                kwargs["quantization_config"] = BitsAndBytesConfig(
                    load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16)
                kwargs["device_map"] = {"": 0}
            tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
            net = AutoModelForCausalLM.from_pretrained(MODEL_NAME, **kwargs)
            if ADAPTER_PATH:
                from peft import PeftModel
                net = PeftModel.from_pretrained(net, ADAPTER_PATH)
            if "device_map" not in kwargs:
                net.to("cuda" if cuda else "cpu")
            _model = {"tokenizer": tokenizer, "net": net.eval()}
        return _model


def _api_chat(msgs, max_tokens=None):
    """One chat completion from the OpenAI-compatible API, retrying rate limits and server errors."""
    if not API_MODEL or not API_KEY:
        raise TranslationError("Set LLM_API_MODEL and LLM_API_KEY to use LLM_API_BASE_URL.")
    body = {"model": API_MODEL, "messages": msgs, "max_tokens": min(API_MAX_TOKENS, max_tokens or API_MAX_TOKENS)}
    if API_TEMPERATURE:
        body["temperature"] = float(API_TEMPERATURE)
    if API_REASONING_EFFORT:
        body["reasoning_effort"] = API_REASONING_EFFORT
    body.update(API_EXTRA_BODY)
    request = urllib.request.Request(
        API_BASE_URL.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {API_KEY}"},
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=API_TIMEOUT) as response:
                return json.loads(response.read())["choices"][0]["message"]["content"] or ""
        except urllib.error.HTTPError as error:
            detail = error.read()[:1000].decode("utf-8", "replace")
            # a used-up daily quota does not recover within the retries
            daily_quota = error.code == 429 and "per day" in detail.lower()
            if error.code in (429, 500, 502, 503, 504) and attempt < 3 and not daily_quota:
                time.sleep(5 * (attempt + 1))
                continue
            raise TranslationError(f"LLM API returned HTTP {error.code}: {detail[:300]}", daily_quota) from error
        except urllib.error.URLError as error:
            if attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise TranslationError(f"LLM API is unreachable: {error.reason}") from error
        except TimeoutError as error:
            # a self-hosted endpoint (vLLM) occasionally stalled for over API_TIMEOUT; the
            # same request answered normally when sent again (3 of ~200 test requests)
            if attempt < 1:
                continue
            raise TranslationError(f"LLM API timed out after {API_TIMEOUT} s") from error
    return ""


def uses_local_model():
    """True when translations come from the local Qwen model rather than an API."""
    return not API_BASE_URL


@torch.inference_mode()
def chat(msgs, max_new_tokens):
    if API_BASE_URL:
        return _api_chat(msgs, max_new_tokens if API_TOKEN_BUDGET else None)
    model = load_model()
    tokenizer, net = model["tokenizer"], model["net"]
    prompt = tokenizer.apply_chat_template(
        msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
    inputs = tokenizer(prompt, return_tensors="pt").to(net.device)
    with _generate_lock:
        output = net.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            do_sample=False,
            repetition_penalty=1.05,
            pad_token_id=tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id,
        )
    return tokenizer.decode(output[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)


def _translate_line(page):
    line = page["lines"][0]
    text = chat(messages(page, "line"), max_new_tokens=160)
    got = parse_output(text, [line["id"]]).get(line["id"])
    if got:
        return got
    first = next((t.strip() for t in text.splitlines() if t.strip()), "")
    return first.split("]", 1)[-1].strip() if first.startswith("[") else first


def unusable(translation, ja):
    """True for an answer to re-translate on its own: empty, Japanese left in it, or runaway text."""
    return (not translation or bool(_JAPANESE_RE.search(translation))
            or len(translation) > RUNAWAY_FACTOR * len(ja) + RUNAWAY_SLACK)


def _translate_chunk(page, level):
    ids = [line["id"] for line in page["lines"]]
    if level == "line":
        return {sub["lines"][0]["id"]: _translate_line(sub) for sub in single_line_pages(page)}, 0
    text = chat(messages(page, level), max_new_tokens=min(2048, 64 + 48 * len(ids)))
    got = parse_output(text, ids)
    missing = [line["id"] for line in page["lines"] if unusable(got.get(line["id"]), line["ja"])]
    for sub in single_line_pages(page):
        if sub["lines"][0]["id"] in missing:
            got[sub["lines"][0]["id"]] = _translate_line(sub)
    return {i: got.get(i, "") for i in ids}, len(missing)


def translate_record(record, level=LEVEL):
    """Translate one page record.

    Returns ({line id: Indonesian text}, {"format_fail": n}); format_fail counts
    lines the page-level answer skipped or left unusable (Japanese left, runaway
    length) and that were re-translated one by one.
    """
    lines = record["lines"]
    translations, format_fail = {}, 0
    for start in range(0, len(lines), MAX_LINES_PER_CALL):
        chunk = lines[start:start + MAX_LINES_PER_CALL]
        speakers = {line["speaker"] for line in chunk if line["speaker"]}
        panels = {line["panel"] for line in chunk}
        sub = {
            **record,
            "lines": chunk,
            "characters": {k: v for k, v in record.get("characters", {}).items() if k in speakers},
            "panels": {k: v for k, v in record.get("panels", {}).items() if k in panels},
        }
        got, missing = _translate_chunk(sub, level)
        translations.update(got)
        format_fail += missing
    for line in lines:
        if line["speaker"] == SFX_SPEAKER and translations.get(line["id"]):
            translations[line["id"]] = " ".join(_SFX_MARKS_RE.sub("", translations[line["id"]]).split())
    return translations, {"format_fail": format_fail}
