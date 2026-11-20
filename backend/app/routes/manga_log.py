"""Readable log messages for every stage of the /translate pipeline.

Each function returns the lines of one log message: the first line is the
stage summary, the rest are per-page details. The ids (text-3, char-1,
panel-2, face-0, sfx-0) are those of the `pages` structure from
build_page_layout, so one text can be followed through every stage.
"""
import json
from collections import Counter

LABEL_ORDER = ("frame", "text", "body", "face", "onomatopoeia")


def _ja(text):
    return f"「{' '.join(text.split())}」" if text else "(no text)"


def _texts(pages):
    return [text for page in pages for text in page["texts"]]


def _speaker_ids(page):
    return {text["speaker"]["character_id"] for text in page["texts"] if text["speaker"]}


def _per_text(lines, pages, describe):
    """One indented line per text, grouped under a page header."""
    for page in pages:
        if not page["texts"]:
            lines.append(f"  page {page['page_number']}: no texts")
            continue
        lines.append(f"  page {page['page_number']}:")
        lines.extend(f"    {text['id']:<8} {describe(page, text)}" for text in page["texts"])
    return lines


def detection_lines(detections, seconds):
    total = sum(len(boxes) for boxes in detections)
    lines = [f"YOLO found {total} boxes on {len(detections)} pages ({seconds:.1f} s)."]
    for number, boxes in enumerate(detections, 1):
        confidences = {}
        for box in boxes:
            confidences.setdefault(box["label"], []).append(box["confidence"])
        labels = sorted(confidences, key=lambda label: (
            LABEL_ORDER.index(label) if label in LABEL_ORDER else len(LABEL_ORDER), label))
        parts = [
            f"{len(confidences[label])} {label} (conf {min(confidences[label]):.2f}-{max(confidences[label]):.2f})"
            for label in labels
        ]
        lines.append(f"  page {number}: {', '.join(parts) or 'nothing detected'}")
    return lines


def layout_lines(pages, seconds):
    def count(key):
        return sum(len(page[key]) for page in pages)

    lines = [
        f"Reading order: {count('panels')} panels, {count('texts')} texts, {count('characters')} characters, "
        f"{count('faces')} faces, {count('onomatopoeia')} onomatopoeia after duplicate removal ({seconds:.1f} s)."
    ]
    for page in pages:
        lines.append(
            f"  page {page['page_number']}: {len(page['panels'])} panels, {len(page['texts'])} texts, "
            f"{len(page['characters'])} characters, {len(page['faces'])} faces, "
            f"{len(page['onomatopoeia'])} onomatopoeia"
        )
        # texts in reading order, grouped by the panel they sit in
        groups = []
        for text in page["texts"]:
            if groups and groups[-1][0] == text["panel_id"]:
                groups[-1][1].append(text["id"])
            else:
                groups.append((text["panel_id"], [text["id"]]))
        for panel_id, ids in groups:
            lines.append(f"    {panel_id or 'no panel':<9} {' -> '.join(ids)}")
        characters = [
            f"{character['id']} ({character['panel_id'] or 'no panel'}, "
            + ("face only" if character["source"] == "face"
               else f"body + {character['face_id']}" if character["face_id"] else "body") + ")"
            for character in page["characters"]
        ]
        if characters:
            lines.append(f"    characters: {', '.join(characters)}")
    return lines


def ocr_lines(pages, seconds):
    texts = _texts(pages)
    read = sum(1 for text in texts if text["ja"])
    effects = [(page, effect) for page in pages for effect in page["onomatopoeia"] if effect["ocr"]]
    kept = sum(1 for _, effect in effects if effect["ja"])
    lines = [f"OCR read {read} of {len(texts)} texts"
             + (f" and {len(effects)} sound effects, {kept} kept for translation" if effects else "")
             + f" ({seconds:.1f} s)."]
    _per_text(lines, pages, lambda page, text: f"{text['panel_id'] or 'no panel':<9} {_ja(text['ja'])}")
    if effects:
        lines.append("  sound effects (kept only if short kana read with confidence):")
    for page, effect in effects:
        reading = effect["ocr"]
        lines.append(f"    {effect['id']:<8} page {page['page_number']:<3} {_ja(reading['text']):<14} "
                     f"conf {reading['confidence']:.2f}  {'kept' if effect['ja'] else 'skipped'}")
    return lines


def typography_lines(pages, seconds):
    analysed = [text["typography"] for text in _texts(pages) if text["typography"]]
    lines = [
        f"Typography analysed {len(analysed)} of {len(_texts(pages))} texts: "
        f"{sum(1 for t in analysed if t['orientation'] == 'vertical')} vertical, "
        f"{sum(1 for t in analysed if t['font_weight'] == 'bold')} bold, "
        f"{sum(1 for t in analysed if t.get('size_from_page'))} sizes taken from the page median ({seconds:.1f} s)."
    ]

    def describe(page, text):
        typography = text["typography"]
        if not typography:
            return "not analysed"
        size = f"{typography['font_size']:.1f} pt" + (" (page median)" if typography.get("size_from_page") else "")
        return (f"{typography['orientation']:<10} {size:<22} stroke {typography['stroke']:<5.2f} "
                f"{typography['font_weight']:<7} ink {typography['color']:>3} on {typography['background']:>3}")

    return _per_text(lines, pages, describe)


def speaker_lines(pages, seconds, threshold):
    texts = _texts(pages)
    assigned = sum(1 for text in texts if text["speaker"])
    lines = [f"GATv2 assigned speakers to {assigned} of {len(texts)} texts "
             f"(threshold {threshold:.2f}, {seconds:.1f} s)."]
    for page in pages:
        header = f"  page {page['page_number']}:"
        if not page["texts"]:
            lines.append(f"{header} no texts")
            continue
        if not page["characters"]:
            lines.append(f"{header} no characters detected, so no speakers")
            continue
        counts = Counter(text["speaker"]["character_id"] for text in page["texts"] if text["speaker"])
        lines.append(f"{header} speakers " + (", ".join(
            f"{character_id} x{count}" for character_id, count in counts.most_common()) or "none"))
        for text in page["texts"]:
            speaker = text["speaker"]
            target = f"{speaker['character_id']} {speaker['probability']:.2f}" if speaker else "none"
            candidates = ", ".join(
                f"{candidate['character_id']} {candidate['probability']:.2f} (raw {candidate['raw_probability']:.2f})"
                for candidate in text["speaker_candidates"]
            ) or "no candidates"
            lines.append(f"    {text['id']:<8} -> {target:<12} [{candidates}]  {_ja(text['ja'])}")
    return lines


def identity_lines(pages, seconds):
    identified = [(page, character) for page in pages for character in page["characters"] if character["identity"]]
    if not identified:
        return [f"Identity skipped: every character box is its own person ({seconds:.1f} s)."]
    people = {}
    for page, character in identified:
        people.setdefault(character["identity"], []).append((page, character))
    crops = Counter(character["identity_crop"] for _, character in identified)
    lines = [f"Identity grouped {len(identified)} characters into {len(people)} people "
             f"({crops['face']} from face crops, {crops['head']} from head crops; {seconds:.1f} s)."]
    for person, members in sorted(people.items(), key=lambda item: int(item[0].split("-")[1])):
        speaking = sum(1 for page, character in members if character["id"] in _speaker_ids(page))
        boxes = ", ".join(
            f"p{page['page_number']}:{character['id']}" + ("*" if character["id"] in _speaker_ids(page) else "")
            for page, character in members
        )
        lines.append(f"  {person:<10} {len(members):>2} boxes, {speaking} speaking (*): {boxes}")
    return lines


def tagger_lines(pages, seconds):
    panels = [panel for page in pages for panel in page["panels"]]
    described = sum(len(_speaker_ids(page)) for page in pages)
    lines = [f"Tagger tagged {sum(1 for panel in panels if panel.get('tags'))} of {len(panels)} panels "
             f"and described {described} speaking characters ({seconds:.1f} s)."]
    for page in pages:
        speakers = _speaker_ids(page)
        characters = [character for character in page["characters"] if character["id"] in speakers]
        if not page["panels"] and not characters:
            lines.append(f"  page {page['page_number']}: no panels and no speakers")
            continue
        lines.append(f"  page {page['page_number']}:")
        for panel in page["panels"]:
            lines.append(f"    {panel['id']:<9} {', '.join(panel.get('tags', [])) or '(no tags)'}")
        for character in characters:
            crops = "+".join(name for name, used in (
                ("face", character["face_id"]), ("body", character["source"] == "body")) if used)
            lines.append(
                f"    {character['id']:<9} [{crops}] gender {character['gender'] or 'unknown'}; "
                f"emotions {', '.join(character['emotions']) or '-'}; tags {', '.join(character['tags']) or '-'}"
            )
    return lines


def record_json(record):
    """A page record as valid JSON with one panel, character or line per row."""
    def dump(value):
        return json.dumps(value, ensure_ascii=False)

    rows = ["{"]
    items = list(record.items())
    for index, (key, value) in enumerate(items):
        comma = "," if index < len(items) - 1 else ""
        if isinstance(value, dict) and value:
            entries = [f"    {dump(name)}: {dump(entry)}" for name, entry in value.items()]
            rows += [f"  {dump(key)}: {{", ",\n".join(entries), f"  }}{comma}"]
        elif isinstance(value, list) and value:
            rows += [f"  {dump(key)}: [", ",\n".join(f"    {dump(entry)}" for entry in value), f"  ]{comma}"]
        else:
            rows.append(f"  {dump(key)}: {dump(value)}{comma}")
    rows.append("}")
    return "\n".join(rows)


def translation_lines(record, translations, format_fail, seconds):
    """The page record sent to the LLM, with each line's answer added as `translation`."""
    merged = {
        **record,
        "lines": [{**line, "translation": translations.get(line["id"], "")} for line in record["lines"]],
    }
    return [
        f"Translated page {record['page']}: {len(record['lines'])} lines, "
        f"{format_fail} needed the per-line fallback ({seconds:.1f} s).",
        record_json(merged),
    ]


def typeset_lines(pages, report, seconds):
    placed = [item for item in report if "skipped" not in item]
    fits = sum(1 for item in placed if item["fits"])
    effects = sum(1 for item in placed if item.get("kind") == "sfx")
    skipped = len(report) - len(placed)
    lines = [
        f"Typeset {len(placed)} texts ({effects} sound effects); {fits} fit inside their area"
        + (f"; {skipped} sound effects skipped" if skipped else "") + f" ({seconds:.1f} s)."
    ]
    translations = {
        (page["page_number"], item["id"]): item["translation"]
        for page in pages
        for item in page["texts"] + page["onomatopoeia"]
    }
    current = None
    for item in report:
        if item["page"] != current:
            current = item["page"]
            lines.append(f"  page {current}:")
        if "skipped" in item:
            lines.append(f"    {item['id']:<8} skipped: {item['skipped']}")
            continue
        place = "sfx" if item.get("kind") == "sfx" else "balloon" if item["in_balloon"] else "free area"
        size = f"{item['font_size']}/{item['max_size']} px"
        lines.append(
            f"    {item['id']:<8} {place:<9} {size:<10} {item['font_weight']:<7} {item['lines']:>2} lines  "
            f"ink {item['fill']:>3}  {'fits' if item['fits'] else 'OVERFLOW':<8} "
            f"{json.dumps(translations.get((item['page'], item['id'])) or '', ensure_ascii=False)}"
        )
    return lines
