import math
import os
from pathlib import Path
from threading import Lock

import torch
import torch.nn as nn
import torchvision.transforms.functional as TF
from PIL import Image
from torch_geometric.data import HeteroData
from torch_geometric.nn import GATv2Conv, HeteroConv
from torchvision.models import resnet50
from torchvision.ops import roi_align

from app.ml.manga_pdf import model_scale, open_pdf, render_page, scale_box

MODEL_PATH = Path(os.getenv(
    "GATV2_MODEL_PATH",
    Path(__file__).resolve().parents[2] / "models" / "manga_gatv2_speaker_attributor.pt",
))

SPEAKER_THRESHOLD = 0.5
TOP_CANDIDATES = 3

SPEAKER_EDGE = ("text", "spoken_by_body", "body")
NODE_TYPES = ("text", "face", "body", "panel")

SCALE_FACTOR = 0.5
IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)

DIST_PENALTY_STRENGTH = 6.0
DIST_HARD_CUTOFF = 0.45
CONFIDENCE_OVERRIDE = 4.0

_RELATIONS = (
    ("text", "spoken_by_body", "body"),
    ("body", "rev_spoken_by_body", "text"),
    ("text", "inside", "panel"),
    ("panel", "rev_inside_text", "text"),
    ("face", "inside", "panel"),
    ("panel", "rev_inside_face", "face"),
    ("body", "inside", "panel"),
    ("panel", "rev_inside_body", "body"),
    ("face", "belongs_to", "body"),
    ("body", "rev_belongs_to_face", "face"),
)


# The layer names and the graph features must match Gatv2.ipynb, or the checkpoint does not load.
class MangaSpeakerAttributor(nn.Module):

    def __init__(self, node_dim=128, edge_attr_dim=2):
        super().__init__()

        resnet = resnet50(weights=None)
        self.backbone = nn.Sequential(*list(resnet.children())[:-2])
        for param in self.backbone.parameters():
            param.requires_grad = False

        self.pool = nn.AdaptiveAvgPool2d((1, 1))
        self.vis_proj = nn.Linear(2048, 64)

        self.spatial_proj = nn.Sequential(
            nn.Linear(8, 64),
            nn.ReLU(),
            nn.Linear(64, 64)
        )
        self.node_proj = nn.Linear(128, node_dim)

        self.conv1 = HeteroConv({
            relation: GATv2Conv(
                (node_dim, node_dim),
                node_dim,
                heads=2,
                concat=False,
                add_self_loops=False,
            )
            for relation in _RELATIONS
        }, aggr="sum")

        self.edge_predictor = nn.Sequential(
            nn.Linear((node_dim * 2) + edge_attr_dim, 64),
            nn.ReLU(),
            nn.Dropout(0.2),
            nn.Linear(64, 1)
        )

    def extract_node_features(self, feat_map, abs_boxes, spatial_x):
        if abs_boxes.shape[0] == 0:
            return torch.empty((0, 128), device=feat_map.device)

        batch_idx = torch.zeros((abs_boxes.shape[0], 1), device=abs_boxes.device)
        rois = torch.cat([batch_idx, abs_boxes], dim=-1)
        crops = roi_align(feat_map, rois, output_size=(7, 7), spatial_scale=1 / 32)
        pooled_crops = self.pool(crops).flatten(1)

        vis_emb = self.vis_proj(pooled_crops)
        spatial_emb = self.spatial_proj(spatial_x)
        return self.node_proj(torch.cat([vis_emb, spatial_emb], dim=-1))

    def forward(self, data, img_tensor):
        self.backbone.eval()
        with torch.no_grad():
            feat_map = self.backbone(img_tensor)

        x_dict = {}
        for rtype in NODE_TYPES:
            if rtype in data.node_types and hasattr(data[rtype], "abs_boxes") and data[rtype].abs_boxes.shape[0] > 0:
                x_dict[rtype] = self.extract_node_features(feat_map, data[rtype].abs_boxes, data[rtype].x)
            else:
                x_dict[rtype] = torch.empty((0, 128), device=img_tensor.device)

        edge_type = SPEAKER_EDGE
        if edge_type not in data.edge_index_dict or data[edge_type].edge_index.shape[1] == 0:
            return torch.empty(0, device=img_tensor.device)

        e_tb = data[edge_type].edge_index
        edge_index_dict = {
            edge_type: e_tb,
            ("body", "rev_spoken_by_body", "text"): torch.stack([e_tb[1], e_tb[0]], dim=0)
        }

        for src, rel, dst, rev_rel in [
            ("text", "inside", "panel", "rev_inside_text"),
            ("face", "inside", "panel", "rev_inside_face"),
            ("body", "inside", "panel", "rev_inside_body"),
        ]:
            key = (src, rel, dst)
            if key in data.edge_index_dict and data[key].edge_index.shape[1] > 0:
                e = data[key].edge_index
                edge_index_dict[key] = e
                edge_index_dict[(dst, rev_rel, src)] = torch.stack([e[1], e[0]], dim=0)

        fb_key = ("face", "belongs_to", "body")
        if fb_key in data.edge_index_dict and data[fb_key].edge_index.shape[1] > 0:
            e_fb = data[fb_key].edge_index
            edge_index_dict[fb_key] = e_fb
            edge_index_dict[("body", "rev_belongs_to_face", "face")] = torch.stack([e_fb[1], e_fb[0]], dim=0)

        node_embs = self.conv1(x_dict, edge_index_dict)

        for rtype in NODE_TYPES:
            if rtype in node_embs and node_embs[rtype].numel() > 0:
                node_embs[rtype] = node_embs[rtype] + x_dict[rtype]
            else:
                node_embs[rtype] = x_dict[rtype]

        t_emb = node_embs["text"][e_tb[0]]
        b_emb = node_embs["body"][e_tb[1]]
        e_attr = data[edge_type].edge_attr

        return self.edge_predictor(torch.cat([t_emb, b_emb, e_attr], dim=-1)).squeeze(-1)


def load_speaker_model(checkpoint_path, device):
    model = MangaSpeakerAttributor()
    checkpoint = torch.load(checkpoint_path, map_location=device, weights_only=True)
    model.load_state_dict(checkpoint["model_state_dict"])
    return model.to(device).eval()


_model = None
_device = None
_load_lock = Lock()
_infer_lock = Lock()


def load_model():
    global _model, _device
    with _load_lock:
        if _model is None:
            if not MODEL_PATH.is_file():
                raise FileNotFoundError(f"GATv2 model not found at {MODEL_PATH}")
            _device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            _model = load_speaker_model(MODEL_PATH, _device)
        return _model, _device


def predict_speakers(image, distance_penalty=True, **graph_inputs):
    """Score every text-character edge of one page."""
    graph = build_speaker_graph(**graph_inputs)
    model, device = load_model()
    with _infer_lock:
        raw_probabilities, probabilities = score_speaker_edges(
            model, graph, image, device, distance_penalty=distance_penalty
        )
    return graph[SPEAKER_EDGE].edge_index, raw_probabilities, probabilities


def _spatial_features(boxes, page_w, page_h):
    if len(boxes) == 0:
        return torch.empty((0, 8), dtype=torch.float)

    boxes_tensor = torch.tensor(boxes, dtype=torch.float)
    x1, y1, x2, y2 = boxes_tensor.unbind(dim=1)
    w = (x2 - x1).clamp(min=1.0)
    h = (y2 - y1).clamp(min=1.0)
    cx = (x1 + x2) / 2.0
    cy = (y1 + y2) / 2.0
    return torch.stack(
        [x1 / page_w, y1 / page_h, x2 / page_w, y2 / page_h,
         cx / page_w, cy / page_h, w / page_w, h / page_h],
        dim=1,
    )


def _boxes_tensor(boxes):
    if len(boxes) == 0:
        return torch.empty((0, 4), dtype=torch.float)
    return torch.tensor(boxes, dtype=torch.float)


def _edge_index(pairs):
    if len(pairs) == 0:
        return torch.empty((2, 0), dtype=torch.long)
    return torch.tensor(pairs, dtype=torch.long).t().contiguous()


def build_speaker_graph(
    text_boxes,
    face_boxes,
    body_boxes,
    panel_boxes,
    text_panels,
    face_panels,
    body_panels,
    face_bodies,
    page_w,
    page_h,
):
    """Build the HeteroData graph for one page."""
    data = HeteroData()
    diag_len = math.sqrt(page_w ** 2 + page_h ** 2)

    for rtype, boxes in (
        ("text", text_boxes),
        ("face", face_boxes),
        ("body", body_boxes),
        ("panel", panel_boxes),
    ):
        data[rtype].abs_boxes = _boxes_tensor(boxes)
        data[rtype].x = _spatial_features(boxes, page_w, page_h)

    candidate_edges, edge_attrs = [], []
    for t_idx, t_box in enumerate(text_boxes):
        t_pid = text_panels[t_idx]
        t_center = ((t_box[0] + t_box[2]) / 2.0, (t_box[1] + t_box[3]) / 2.0)
        for b_idx, b_box in enumerate(body_boxes):
            b_pid = body_panels[b_idx]
            b_center = ((b_box[0] + b_box[2]) / 2.0, (b_box[1] + b_box[3]) / 2.0)
            dist = math.sqrt(
                (t_center[0] - b_center[0]) ** 2 + (t_center[1] - b_center[1]) ** 2
            ) / (diag_len + 1e-6)

            if t_pid == -1 or b_pid == -1:
                crosspanel_flag = 0.5
            elif t_pid == b_pid:
                crosspanel_flag = 0.0
            else:
                crosspanel_flag = 1.0

            candidate_edges.append([t_idx, b_idx])
            edge_attrs.append([dist, crosspanel_flag])

    data[SPEAKER_EDGE].edge_index = _edge_index(candidate_edges)
    data[SPEAKER_EDGE].edge_attr = (
        torch.tensor(edge_attrs, dtype=torch.float)
        if edge_attrs
        else torch.empty((0, 2), dtype=torch.float)
    )

    for rtype, panel_ids in (
        ("text", text_panels),
        ("face", face_panels),
        ("body", body_panels),
    ):
        data[(rtype, "inside", "panel")].edge_index = _edge_index(
            [[i, p] for i, p in enumerate(panel_ids) if p != -1]
        )
    data[("face", "belongs_to", "body")].edge_index = _edge_index(
        [[f, b] for f, b in enumerate(face_bodies) if b != -1]
    )
    return data


@torch.no_grad()
def score_speaker_edges(model, graph, image, device, distance_penalty=True):
    """Score every text-body edge of `graph` on the full-size page `image`."""
    scaled_w = int(image.width * SCALE_FACTOR)
    scaled_h = int(image.height * SCALE_FACTOR)
    resized_img = image.resize((scaled_w, scaled_h), Image.Resampling.BILINEAR)

    mean = torch.tensor(IMAGENET_MEAN, device=device).view(1, 3, 1, 1)
    std = torch.tensor(IMAGENET_STD, device=device).view(1, 3, 1, 1)
    img_tensor = (TF.to_tensor(resized_img).unsqueeze(0).to(device) - mean) / std

    scaled_graph = graph.clone()
    for rtype in NODE_TYPES:
        scaled_graph[rtype].abs_boxes = scaled_graph[rtype].abs_boxes * SCALE_FACTOR
    scaled_graph = scaled_graph.to(device)

    logits = model(scaled_graph, img_tensor)
    if logits.numel() == 0:
        empty = torch.empty(0)
        return empty, empty

    raw_probabilities = torch.sigmoid(logits)
    if not distance_penalty:
        return raw_probabilities.cpu(), raw_probabilities.cpu()

    edge_attr = scaled_graph[SPEAKER_EDGE].edge_attr
    dist, crosspanel_flag = edge_attr[:, 0], edge_attr[:, 1]
    adjusted_logits = logits - DIST_PENALTY_STRENGTH * dist * (0.5 + crosspanel_flag)
    far_and_unsure = (
        (dist > DIST_HARD_CUTOFF)
        & (crosspanel_flag >= 0.5)
        & (logits < CONFIDENCE_OVERRIDE)
    )
    adjusted_logits = torch.where(
        far_and_unsure, torch.full_like(adjusted_logits, -10.0), adjusted_logits
    )
    return raw_probabilities.cpu(), torch.sigmoid(adjusted_logits).cpu()


def attribute_speakers(pdf_bytes, pages):
    """Fill `speaker` and `speaker_candidates` of every text in `pages`."""
    with open_pdf(pdf_bytes) as document:
        for page, layout in zip(document, pages):
            texts, characters, faces = layout["texts"], layout["characters"], layout["faces"]
            if not texts or not characters:
                continue

            scale = model_scale(page)
            image = render_page(page, scale)
            panel_indexes = {panel["id"]: index for index, panel in enumerate(layout["panels"])}
            character_indexes = {character["id"]: index for index, character in enumerate(characters)}

            def pixels(items):
                return [scale_box(item["bbox"], scale) for item in items]

            def panels_of(items):
                return [panel_indexes.get(item["panel_id"], -1) for item in items]

            edge_index, raw_probabilities, probabilities = predict_speakers(
                image,
                text_boxes=pixels(texts),
                face_boxes=pixels(faces),
                body_boxes=pixels(characters),
                panel_boxes=pixels(layout["panels"]),
                text_panels=panels_of(texts),
                face_panels=panels_of(faces),
                body_panels=panels_of(characters),
                face_bodies=[character_indexes.get(face["character_id"], -1) for face in faces],
                page_w=image.width,
                page_h=image.height,
            )

            candidates = [[] for _ in texts]
            for (text_index, character_index), raw, probability in zip(
                edge_index.t().tolist(), raw_probabilities.tolist(), probabilities.tolist()
            ):
                candidates[text_index].append((probability, raw, characters[character_index]["id"]))

            for text, text_candidates in zip(texts, candidates):
                text_candidates.sort(reverse=True)
                text["speaker_candidates"] = [
                    {
                        "character_id": character_id,
                        "probability": round(probability, 4),
                        "raw_probability": round(raw, 4),
                    }
                    for probability, raw, character_id in text_candidates[:TOP_CANDIDATES]
                ]
                if text_candidates and text_candidates[0][0] >= SPEAKER_THRESHOLD:
                    best = text["speaker_candidates"][0]
                    text["speaker"] = {
                        "character_id": best["character_id"],
                        "probability": best["probability"],
                    }
    return pages
