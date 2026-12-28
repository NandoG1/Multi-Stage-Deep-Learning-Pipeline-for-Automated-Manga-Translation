import numpy as np

from app.ml.manga_pdf import open_pdf, reader_scale, render_page, scale_box
from app.ml.manga_tagger import load_model, predict_probs

EMOTIONS = ["anger", "disgust", "fear", "joy", "neutral", "sadness", "surprise"]
EMOTION_TAGS = {
    "joy": ["smile", "grin", "laughing", ":d", "^ ^", "happy", ":)", "open mouth smile", "teeth smile"],
    "anger": ["angry", "clenched teeth", "annoyed", "v-shaped eyebrows", "furrowed brow", "anger vein", "glaring",
              "shouting"],
    "sadness": ["crying", "tears", "sad", "streaming tears", "crying with eyes open", "teardrop"],
    "surprise": ["surprised", "o o", "wide-eyed", ":o", "constricted pupils", "shocked"],
    "fear": ["scared", "nervous", "trembling", "shaded face", "turn pale", "nervous sweating", "frightened"],
    "disgust": ["disgust", "disgusted", "grimace"],
}
GENDER_TAGS = {"female": ["1girl", "2girls", "multiple girls"], "male": ["1boy", "2boys", "multiple boys", "male focus"]}
EMOTION_THRESHOLD = 0.25
GENDER_THRESHOLD = 0.35
GENDER_CONFIDENT = 0.9
GENDER_WEAK = 0.7
FACE_MARGIN = 0.3
BODY_MARGIN = 0.05
TAG_THRESHOLD = 0.35
TOP_TAGS = 8


def crop(image, box, margin):
    """Crop an xyxy box grown by `margin` of its longer side, clamped to the image."""
    x0, y0, x1, y1 = box
    grow = margin * max(x1 - x0, y1 - y0)
    return image.crop((max(0, x0 - grow), max(0, y0 - grow), min(image.width, x1 + grow), min(image.height, y1 + grow)))


def _columns(names, tags):
    index = {tag: i for i, tag in enumerate(tags)}
    return [index[name] for name in names if name in index]


def _gender(probs, tags):
    scores = {gender: probs[_columns(names, tags)].max() for gender, names in GENDER_TAGS.items()}
    gender = max(scores, key=scores.get)
    return (gender, float(scores[gender])) if scores[gender] >= GENDER_THRESHOLD else (None, 0.0)


def _decide_gender(face, body):
    if face[0] is None or body[0] is None:
        return face[0] or body[0]
    if face[0] == body[0]:
        return face[0]
    for strong, weak in ((face, body), (body, face)):
        if strong[1] >= GENDER_CONFIDENT and weak[1] < GENDER_WEAK:
            return strong[0]
    return None


def describe_characters(page_image, characters):
    """Gender and emotions per character."""
    crops, owners = [], []
    for index, character in enumerate(characters):
        for kind, margin in (("face_box", FACE_MARGIN), ("body_box", BODY_MARGIN)):
            box = character.get(kind)
            if box is not None and box[2] > box[0] and box[3] > box[1]:
                crops.append(crop(page_image, box, margin))
                owners.append((index, kind))
    results = [{"gender": None, "emotions": [], "tags": []} for _ in characters]
    if not crops:
        return results

    tags = load_model()["tags"]
    probs = predict_probs(crops)
    per_character = {}
    for (index, kind), row in zip(owners, probs):
        per_character.setdefault(index, {})[kind] = row

    for index, rows in per_character.items():
        combined = np.max(np.stack(list(rows.values())), axis=0)
        emotions = [
            emotion for emotion, names in EMOTION_TAGS.items()
            if combined[_columns(names, tags)].max(initial=0.0) >= EMOTION_THRESHOLD
        ]
        face = _gender(rows["face_box"], tags) if "face_box" in rows else (None, 0.0)
        body = _gender(rows["body_box"], tags) if "body_box" in rows else (None, 0.0)
        top = np.argsort(-combined)[:TOP_TAGS]
        results[index] = {
            "gender": _decide_gender(face, body),
            "emotions": sorted(emotions) or ["neutral"],
            "tags": [tags[i] for i in top if combined[i] > TAG_THRESHOLD],
        }
    return results


def describe_page_characters(pdf_bytes, pages):
    """Fill `gender`, `emotions` and `tags` of every character that speaks a text."""
    with open_pdf(pdf_bytes) as document:
        for page, layout in zip(document, pages):
            speakers = {text["speaker"]["character_id"] for text in layout["texts"] if text["speaker"]}
            characters = [character for character in layout["characters"] if character["id"] in speakers]
            if not characters:
                continue
            scale = reader_scale(page)
            image = render_page(page, scale)
            faces = {face["id"]: face for face in layout["faces"]}
            crops = []
            for character in characters:
                face = faces.get(character["face_id"])
                has_body = character["source"] == "body"
                crops.append({
                    "face_box": scale_box(face["bbox"], scale) if face else None,
                    "body_box": scale_box(character["bbox"], scale) if has_body else None,
                })
            for character, context in zip(characters, describe_characters(image, crops)):
                character.update(context)
    return pages
