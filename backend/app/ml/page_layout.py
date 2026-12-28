from app.ml.manga_pdf import open_pdf

DUPLICATE_IOU = 0.6
# A face without a detected body becomes its own character, so its dialogue can still get a speaker.
SPEAKER_FACE_AS_BODY = True


def find_container(bbox, candidate_boxes):
    """Index of the smallest candidate box containing the center of `bbox`, or -1."""
    cx = (bbox[0] + bbox[2]) / 2.0
    cy = (bbox[1] + bbox[3]) / 2.0
    best_index, best_area = -1, None
    for index, (x0, y0, x1, y1) in enumerate(candidate_boxes):
        if x0 <= cx <= x1 and y0 <= cy <= y1:
            area = (x1 - x0) * (y1 - y0)
            if best_area is None or area < best_area:
                best_index, best_area = index, area
    return best_index


def _group_overlapping(items, axis):
    """Group items whose spans on `axis` (0 = x, 1 = y) overlap by at least half of the shorter span."""
    groups = []
    for item in items:
        start, end = item["bbox"][axis], item["bbox"][axis + 2]
        for group in groups:
            overlap = min(end, group["end"]) - max(start, group["start"])
            if overlap >= 0.5 * min(end - start, group["end"] - group["start"]):
                group["items"].append(item)
                group["start"] = min(start, group["start"])
                group["end"] = max(end, group["end"])
                break
        else:
            groups.append({"start": start, "end": end, "items": [item]})
    return groups


def manga_reading_order(items):
    """Traditional manga order: rows top to bottom, columns right to left, then top to bottom."""
    rows = _group_overlapping(sorted(items, key=lambda item: item["bbox"][1]), axis=1)
    ordered = []
    for row in sorted(rows, key=lambda group: group["start"]):
        columns = _group_overlapping(
            sorted(row["items"], key=lambda item: -item["bbox"][2]),
            axis=0,
        )
        for column in sorted(columns, key=lambda group: -group["end"]):
            ordered.extend(sorted(column["items"], key=lambda item: item["bbox"][1]))
    return ordered


def page_reading_order(items, width, height):
    """Reading order over a whole page; a landscape page is a spread, read right page first."""
    if width <= height:
        return manga_reading_order(items)
    middle = width / 2
    right = [item for item in items if (item["bbox"][0] + item["bbox"][2]) / 2 >= middle]
    left = [item for item in items if (item["bbox"][0] + item["bbox"][2]) / 2 < middle]
    return manga_reading_order(right) + manga_reading_order(left)


def box_iou(a, b):
    inter_w = min(a[2], b[2]) - max(a[0], b[0])
    inter_h = min(a[3], b[3]) - max(a[1], b[1])
    if inter_w <= 0 or inter_h <= 0:
        return 0.0
    intersection = inter_w * inter_h
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - intersection
    return intersection / union if union > 0 else 0.0


def drop_duplicate_boxes(items):
    kept = []
    for item in sorted(items, key=lambda entry: -entry["confidence"]):
        if all(box_iou(item["bbox"], other["bbox"]) < DUPLICATE_IOU for other in kept):
            kept.append(item)
    return kept


def build_page_layout(page_number, width, height, page_boxes):
    """Turn one page of YOLO boxes into the structure shared by every later stage.

    All boxes are [x0, y0, x1, y1] in PDF points of that page. Lists are in
    reading order and IDs are page-local:

    {
        "page_number": 1, "width": 595.0, "height": 842.0,
        "panels":     [{"id": "panel-0", "order": 0, "bbox", "confidence"}],
        "texts":      [{"id": "text-0", "order": 0, "bbox", "confidence", "panel_id",
                        "ja": "OCR text" | None, "translation": "Indonesian text" | None,
                        "typography": {"orientation", "font_size", "stroke", "font_weight",
                                       "color", "background", "size_from_page"} | None,
                        "speaker": {"character_id", "probability"} | None,
                        "speaker_candidates": [{"character_id", "probability", "raw_probability"}]}],
        "characters": [{"id": "char-0", "bbox", "confidence", "panel_id", "face_id",
                        "source": "body" | "face",
                        "identity": "person-0" | None,   (same person across all pages of the upload)
                        "identity_crop": "face" | "head" | None,
                        "gender": "female" | "male" | None, "emotions": [...], "tags": [...]}],
        "faces":      [{"id": "face-0", "bbox", "confidence", "panel_id", "character_id"}],
        "onomatopoeia": [{"id": "sfx-0", "bbox", "confidence", "panel_id",
                          "ja": accepted OCR text | None, "ocr": {"text", "confidence"} | None,
                          "translation": "Indonesian sound effect" | None}],
    }
    """
    def entries(label):
        return drop_duplicate_boxes([
            {"bbox": box["bbox"], "confidence": box["confidence"]}
            for box in page_boxes
            if box["label"] == label
        ])

    def with_ids(items, prefix):
        for index, item in enumerate(items):
            item["id"] = f"{prefix}-{index}"
        return items

    def page_order(items):
        return page_reading_order(items, width, height)

    panels = with_ids(page_order(entries("frame")), "panel")
    panel_boxes = [panel["bbox"] for panel in panels]

    def panel_id(bbox):
        index = find_container(bbox, panel_boxes)
        return panels[index]["id"] if index != -1 else None

    for order, panel in enumerate(panels):
        panel["order"] = order

    # Texts follow the panel order; texts outside every panel are ordered between the panels.
    texts_by_panel = {}
    for text in entries("text"):
        text["panel_id"] = panel_id(text["bbox"])
        texts_by_panel.setdefault(text["panel_id"], []).append(text)
    reading_units = [
        {"bbox": panel["bbox"], "texts": texts_by_panel.get(panel["id"], [])}
        for panel in panels
    ] + [
        {"bbox": text["bbox"], "texts": [text]}
        for text in texts_by_panel.get(None, [])
    ]
    texts = []
    for unit in page_order(reading_units):
        texts.extend(manga_reading_order(unit["texts"]))
    with_ids(texts, "text")
    for order, text in enumerate(texts):
        text["order"] = order
        text["ja"] = None
        text["translation"] = None
        text["typography"] = None
        text["speaker"] = None
        text["speaker_candidates"] = []

    bodies = entries("body")
    for body in bodies:
        body["source"] = "body"
    faces = page_order(entries("face"))
    body_boxes = [body["bbox"] for body in bodies]
    face_owners = []
    for face in faces:
        owner = find_container(face["bbox"], body_boxes)
        if owner == -1 and SPEAKER_FACE_AS_BODY:
            bodies.append({
                "bbox": face["bbox"],
                "confidence": face["confidence"],
                "source": "face",
            })
            owner = len(bodies) - 1
        face_owners.append(bodies[owner] if owner != -1 else None)

    characters = with_ids(page_order(bodies), "char")
    for character in characters:
        character["panel_id"] = panel_id(character["bbox"])
        character["face_id"] = None
        character["identity"] = None
        character["identity_crop"] = None
        character["gender"] = None
        character["emotions"] = []
        character["tags"] = []

    with_ids(faces, "face")
    for face, owner in zip(faces, face_owners):
        face["panel_id"] = panel_id(face["bbox"])
        face["character_id"] = owner["id"] if owner else None
        if owner and owner["face_id"] is None:
            owner["face_id"] = face["id"]

    onomatopoeia = with_ids(page_order(entries("onomatopoeia")), "sfx")
    for effect in onomatopoeia:
        effect["panel_id"] = panel_id(effect["bbox"])
        effect["ja"] = None
        effect["ocr"] = None
        effect["translation"] = None

    return {
        "page_number": page_number,
        "width": round(width, 2),
        "height": round(height, 2),
        "panels": panels,
        "texts": texts,
        "characters": characters,
        "faces": faces,
        "onomatopoeia": onomatopoeia,
    }


def build_page_layouts(pdf_bytes, detections):
    with open_pdf(pdf_bytes) as document:
        return [
            build_page_layout(index + 1, page.rect.width, page.rect.height, page_boxes)
            for index, (page, page_boxes) in enumerate(zip(document, detections))
        ]
