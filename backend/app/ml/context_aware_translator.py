import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from collections import Counter
from threading import Lock

import torch

from app.ml.manga_tagger import offload as offload_tagger

logger = logging.getLogger(__name__)

API_BASE_URL = os.getenv("LLM_API_BASE_URL") or None
API_MODEL = os.getenv("LLM_API_MODEL", "")
API_KEY = os.getenv("LLM_API_KEY", "")
API_MAX_TOKENS = int(os.getenv("LLM_API_MAX_TOKENS", "8192"))
API_TEMPERATURE = os.getenv("LLM_API_TEMPERATURE")
API_REASONING_EFFORT = os.getenv("LLM_API_REASONING_EFFORT")
API_EXTRA_BODY = json.loads(os.getenv("LLM_API_EXTRA_BODY") or "{}")
# 1 limits each API answer to the local model's token budget; leave it off for thinking models.
API_TOKEN_BUDGET = os.getenv("LLM_API_TOKEN_BUDGET") == "1"
API_TIMEOUT = 180
# Seconds to wait for a scale-to-zero endpoint, which answers 503 while it starts.
API_COLD_START_WAIT = float(os.getenv("LLM_API_COLD_START_WAIT") or 0)

MODEL_NAME = os.getenv("LLM_MODEL", "Qwen/Qwen3.5-2B")
ADAPTER_PATH = os.getenv("LLM_ADAPTER") or None
if ADAPTER_PATH and not os.path.isabs(ADAPTER_PATH):
    ADAPTER_PATH = os.path.join(os.path.dirname(__file__), "..", "..", ADAPTER_PATH)
LEVEL = os.getenv("LLM_LEVEL", "full")
MAX_LINES_PER_CALL = 30
LOAD_4BIT = True

INCLUDE_PANEL_TAGS = True
STYLE_TAGS = {
    "monochrome", "greyscale", "comic", "border", "black border", "white border",
    "speech bubble", "4koma", "manga", "translated", "english text",
}

LEVELS = ["line", "page", "speaker", "full"]

SFX_SPEAKER = "SFX"
SFX_INSTRUCTION = ("Baris dengan penanda SFX adalah efek suara yang digambar di halaman: terjemahkan menjadi "
                   "satu atau dua kata bahasa Indonesia yang singkat dan ekspresif, bukan kalimat, tanpa tanda "
                   "bintang atau tanda kutip. Bunyi menjadi tiruan bunyi (ドン → Duar, ガタッ → Brak), sedangkan "
                   "keadaan atau gerakan menjadi kata keadaan singkat (ドキッ → Deg, ニコッ → Senyum, "
                   "シーン → Hening).")
_SFX_MARKS_RE = re.compile(r"[*_\"“”'‘’「」『』()\[\]]")

SYSTEM_PROMPT = (
    "Kamu adalah penerjemah manga profesional dari bahasa Jepang ke bahasa Indonesia. "
    "Terjemahkan setiap baris menjadi bahasa Indonesia yang natural dan sesuai karakter: perhatikan siapa "
    "yang berbicara, emosinya, dan situasi adegan. Jaga konsistensi kata ganti dan gaya bicara tiap karakter "
    "dalam satu halaman. Onomatope dan seruan boleh diadaptasi. Keluarkan TEPAT satu baris untuk setiap ID, "
    "dengan format `[ID] terjemahan`, dalam urutan yang sama, tanpa penjelasan tambahan."
)

# Without the fine-tuned adapter the base model copies the Japanese text back.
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
_JAPANESE_RE = re.compile(r"[぀-ヿ㐀-鿿]")
# An answer longer than this (x source length + slack) is a small model looping on one token.
RUNAWAY_FACTOR, RUNAWAY_SLACK = 6, 40
_ECHO_RE = re.compile(r"^([(\[](?i:panel)[^)\]]*[)\]]\s*|[A-Z]{1,2}\s*[:：]\s+)")

_model = None
_load_lock = Lock()
_generate_lock = Lock()


class TranslationError(RuntimeError):
    """The translation backend could not produce an answer."""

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
    if digits.isdigit():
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
    global _model
    with _load_lock:
        if _model is None:
            if ADAPTER_PATH and not os.path.isdir(ADAPTER_PATH):
                raise FileNotFoundError(f"LoRA adapter not found at {ADAPTER_PATH}")
            import importlib.util
            from transformers import AutoModelForCausalLM, AutoTokenizer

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
    started = time.monotonic()
    attempt = 0
    while attempt < 4:
        try:
            with urllib.request.urlopen(request, timeout=API_TIMEOUT) as response:
                return json.loads(response.read())["choices"][0]["message"]["content"] or ""
        except urllib.error.HTTPError as error:
            detail = error.read()[:1000].decode("utf-8", "replace")
            if error.code == 503 and time.monotonic() - started < API_COLD_START_WAIT:
                time.sleep(15)
                continue
            daily_quota = error.code == 429 and "per day" in detail.lower()
            if error.code in (429, 500, 502, 503, 504) and attempt < 3 and not daily_quota:
                time.sleep(5 * (attempt + 1))
                attempt += 1
                continue
            raise TranslationError(f"LLM API returned HTTP {error.code}: {detail[:300]}", daily_quota) from error
        except urllib.error.URLError as error:
            if attempt < 3:
                time.sleep(5 * (attempt + 1))
                attempt += 1
                continue
            raise TranslationError(f"LLM API is unreachable: {error.reason}") from error
        except TimeoutError as error:
            if attempt < 1:
                attempt += 1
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
    """Translate one page record."""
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


def _speaker_letter(index):
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return letters[index % 26] * (index // 26 + 1)


def build_llm_pages(pages):
    """Combine every stage's output into the page records the translation LLM was trained on.

    {"page_id": "page_001", "page": 1,
     "panels": {"p1": {"tags": [...]}},
     "characters": {"A": {"gender": "female", "emotions": ["joy"]}},
     "lines": [{"id": "t01", "src_id": "text-0", "panel": "p1", "speaker": "A", "ja": "..."}]}

    One speaker letter per identified person, shared by all pages of the upload.
    """
    def person(page, character):
        return character.get("identity") or f"page-{page['page_number']}:{character['id']}"

    letters, gender_votes = {}, {}
    for page in pages:
        characters = {character["id"]: character for character in page["characters"]}
        for text in page["texts"]:
            if text["ja"] and text["speaker"]:
                speaker = person(page, characters[text["speaker"]["character_id"]])
                letters.setdefault(speaker, _speaker_letter(len(letters)))
        for character in page["characters"]:
            if character["gender"]:
                gender_votes.setdefault(person(page, character), Counter())[character["gender"]] += 1
    genders = {speaker: votes.most_common(1)[0][0] for speaker, votes in gender_votes.items()}

    records = []
    for page in pages:
        characters = {character["id"]: character for character in page["characters"]}
        panel_labels = {panel["id"]: f"p{panel['order'] + 1}" for panel in page["panels"]}
        appearances = {}
        lines = []
        for text in page["texts"]:
            if not text["ja"]:
                continue
            letter = None
            if text["speaker"]:
                character = characters[text["speaker"]["character_id"]]
                letter = letters[person(page, character)]
                appearances.setdefault(letter, (person(page, character), []))[1].append(character)
            lines.append({
                "id": f"t{len(lines) + 1:02d}",
                "src_id": text["id"],
                "panel": panel_labels.get(text["panel_id"]),
                "speaker": letter,
                "ja": text["ja"],
            })
        for effect in page["onomatopoeia"]:
            if effect["ja"]:
                lines.append({
                    "id": f"t{len(lines) + 1:02d}",
                    "src_id": effect["id"],
                    "panel": panel_labels.get(effect["panel_id"]),
                    "speaker": SFX_SPEAKER,
                    "ja": effect["ja"],
                })

        used_panels = {line["panel"] for line in lines}
        records.append({
            "page_id": f"page_{page['page_number']:03d}",
            "page": page["page_number"],
            "panels": {
                panel_labels[panel["id"]]: {"tags": panel.get("tags", [])}
                for panel in page["panels"]
                if panel_labels[panel["id"]] in used_panels
            },
            "characters": {
                letter: _person_context(genders.get(appearances[letter][0]), appearances[letter][1])
                for letter in sorted(appearances, key=lambda letter: (len(letter), letter))
            },
            "lines": lines,
        })
    return records


def _person_context(gender, appearances):
    emotions = sorted({emotion for character in appearances for emotion in character["emotions"]})
    if len(emotions) > 1:
        emotions = [emotion for emotion in emotions if emotion != "neutral"]
    context = {}
    if gender:
        context["gender"] = gender
    if emotions:
        context["emotions"] = emotions
    return context


def translate_pages(pages, llm_pages):
    """Fill `translation` of every text; returns (lines translated again one by one, untranslated pages).

    A page that fails keeps its Japanese text. Raises only when no page could be translated.
    """
    format_fail, failed, error = 0, [], None
    if uses_local_model():
        offload_tagger()
    for page, record in zip(pages, llm_pages):
        if not record["lines"]:
            continue
        if error is not None and getattr(error, "daily_quota", False):
            failed.append(page["page_number"])
            continue
        try:
            translations, info = translate_record(record)
        except (OSError, TranslationError) as page_error:
            logger.warning("Page %s was not translated: %s", page["page_number"], page_error)
            error = page_error
            failed.append(page["page_number"])
            continue
        format_fail += info["format_fail"]
        by_source = {line["src_id"]: translations.get(line["id"], "") for line in record["lines"]}
        for item in page["texts"] + page["onomatopoeia"]:
            item["translation"] = by_source.get(item["id"])
    if error is not None and len(failed) == sum(1 for record in llm_pages if record["lines"]):
        raise error
    return format_fail, failed
