# Manga library API

Library endpoints require a valid JWT access token in the `Authorization: Bearer <token>` header.

## Upload

`POST /kai/manga/upload` accepts multipart form fields `files` (one PDF or one or more PDF/image files), `title`, and optional `status`. Supported files are PDF, PNG, JPG, and JPEG (maximum request size: 100 MB). Uploaded files are combined into one PDF in selection order; images become individual PDF pages. The backend stores a compact JPEG rendering of the first page as the cover and records the page count, PDF size, and last-read page.

## Models

Each model lives in `app/ml/` with its path as a constant at the top of the module (overridable by an environment variable), is loaded on first use and then kept for the life of the process: `object_detection.py` (YOLO), `manga_ocr.py`, `gatv2.py`, `character_identity.py`, `panel_tagger.py`, `translator.py`, `inpainting_inference.py`, plus `typography.py` and `typesetter.py`. `app/routes/manga.py` only renders the pages and chains the stages.

## GPU inference

Every model runs on the NVIDIA GPU when PyTorch can see one and on the CPU otherwise (the terminal logs `Inference device: ...` on the first translation). The PyPI build of PyTorch is CPU-only, so install the CUDA build after `pip install -r requirements.txt` (CUDA 13.0 works with drivers that report CUDA 13.0 or newer in `nvidia-smi`; stop the backend first, Windows locks the loaded DLLs):

```
pip install "torch==2.14.1+cu130" "torchvision==0.29.1+cu130" --index-url https://download.pytorch.org/whl/cu130 --extra-index-url https://pypi.org/simple
```

With a 4 GB GPU, a LaMa crop or tagger batch that runs out of GPU memory is redone on the CPU or image by image instead of failing. The OCR (ONNX INT8) stays on the CPU, and the local Qwen model only uses the GPU in 4-bit with `bitsandbytes` installed.

## Translate

`POST /kai/manga/translate` accepts `files` (one PDF or multiple PNG/JPG/JPEG images, without mixing PDFs and images). The pipeline currently runs:

1. Element detection with YOLO (`models/best.pt`, override with `YOLO_MODEL_PATH`): panel, text, face, body, onomatopoeia.
2. Reading order: duplicate boxes of the same class are merged, then panels and the texts inside each panel are ordered right to left and top to bottom. A landscape page is treated as a two-page spread and its right page is read first.
3. OCR with the fine-tuned manga-ocr, exported to ONNX and INT8-quantized (`models/encoder_model_quantized.onnx` and `models/decoder_model_quantized.onnx`, override the folder with `OCR_MODEL_DIR`): each text box is cropped with 10 px padding and read with beam search (2 beams; identical to 4 on the test page at half the time), giving `ja` on every text. It runs on the CPU: the INT8 model's integer ops are not supported by onnxruntime's CUDA provider and measured slower there.
   Sound effects (onomatopoeia boxes with a YOLO confidence of at least 0.5) are read too, without padding, and kept as `ja` only when the reading is short kana (at most 6 kana) with a mean token probability of at least 0.8; their raw reading is stored as `ocr`. The OCR was trained on dialogue: on Manga109 COO sound-effect annotations it reads about half of them nearly right, and 87-91% of the kept readings (about 45% of all). Below a detection confidence of 0.5 the boxes are often dialogue or other writing (665 detections in 12 titles: translated SFX are 97.0% real SFX at 0.5 versus 91.4% without the threshold). Set `TRANSLATE_ONOMATOPOEIA = False` in `app/routes/manga.py` to leave all of them in Japanese.
4. Speaker-to-text with GATv2 (`models/manga_gatv2_speaker_attributor.pt`, override with `GATV2_MODEL_PATH`): each text is linked to the most likely character, or to none when the best score is below the threshold.
5. Character identity with MobileNetV4 (`models/identity/embedder.pt` and `config.json`, override the folder with `IDENTITY_MODEL_DIR`; trained in `skripsi/character/character.ipynb`): every character box is cropped like the training data (its face with a 15% margin, or the top 40% of its body when no face was detected, grayscale, 1170 px high render), embedded into 128 dimensions and clustered over the whole upload (average-linkage, cosine distance, threshold 0.30 chosen on the validation titles). Each character gets `identity` (`person-N`, the same for one person across panels and pages) and `identity_crop`. `build_llm_pages` then gives one speaker letter per person, shared by all pages of the upload in the order people first speak; a person's gender is the majority over all their appearances. On 11 unseen Manga109 test titles (one chapter = 10 images) it reached ARI 0.54 on face crops and 0.41 with the pipeline's face-or-head crops, against 0 without the stage; it still splits some people into two or three letters. Without the model files the stage is skipped with a warning and every character box keeps its own letter.
6. Panel tagging with the fine-tuned WD EVA02 tagger (`models/tagger_fp16.safetensors`, override with `TAGGER_MODEL_PATH`): each panel gets up to 10 Danbooru tags with probability above 0.8.
   Character context (`app/ml/character_context.py`): the same tagger runs on the face and body crop of every character that speaks, and its tags are mapped zero-shot to a gender and to the VisEmoComic emotions, stored as `gender`, `emotions` and `tags` on the character and sent to the LLM under "Karakter". On 670 VisEmoComic-labelled characters of the Manga109 test titles, face + body reached emotion macro-F1 0.560 / top-1 0.637 (face only 0.537 / 0.604, body only 0.516 / 0.555); gender is left out when face and body disagree without one being clearly confident.

7. Translation with Qwen3.5 (`Qwen/Qwen3.5-2B`, override with `LLM_MODEL`; a LoRA adapter can be added with `LLM_ADAPTER`): the stage results are combined into one record per page (`llm_pages`) and translated with the research prompt format (`[t01] terjemahan` per line, `full` context level by default, `LLM_LEVEL` to change). Lines the model skips are translated again one by one. The result is stored as `translation` on every text. Kept sound effects follow the dialogue as lines marked `(SFX)`; the prompt then asks for a short Indonesian onomatopoeia or state word (with a few examples), and asterisks or quotes around the answer are removed.

8. Inpainting with LaMa (`models/generator_fp16.safetensors`, override with `INPAINT_WEIGHTS_PATH`; LaMa repository folder with `LAMA_REPO`) on a 1170 px high grayscale render of the page; the cleaned page replaces the original in the output PDF (pages with nothing to erase are kept as they are). Only texts that received a translation are erased, so a failed OCR or translation leaves the Japanese instead of a blank. Text in a bright balloon is erased glyph by glyph (dark components inside the box, grown towards the furigana side), which keeps balloon outlines, panel borders and nearby sound effects intact; text on artwork or dark backgrounds erases its whole box. Translated sound effects have their whole box erased (a caption drawn over the original left pieces of it visible); untranslated ones stay as drawn (`INPAINT_ONOMATOPOEIA`). It needs the LaMa repository, which is not vendored; clone it once into `backend/third_party` (ignored by git):

```
git clone https://github.com/advimman/lama.git third_party/lama
git -C third_party/lama checkout 786f5936b27fb3dacd2b1ad799e4de968ea697e7
```

9. Typography analysis (`app/ml/typography.py`, runs right after OCR on the original page): Canny edges and OpenCV estimate, per text, the Japanese character size, the stroke thickness (2 × ink area / edge length), the font weight (`bold` when stroke / size ≥ 0.105) and the ink and background gray levels. Sizes far from the page median (punctuation-only text, text over artwork) are replaced by the median. Stored as `typography` on every text.
10. Text rendering and automated typesetting (`app/ml/typesetter.py`, ported from the research repo): on the cleaned page the balloon interior around each text is found by flood fill (larger search windows for narrow vertical boxes, balloons cut by the page edge allowed; leaking, non-convex or drawing-filled areas are rejected). Without a balloon the white area connected to the box is used, or the box itself for text on artwork or dark backgrounds. The largest font size that fits is found by binary search with line widths following the balloon shape; lines share one centre axis, words shorter than 7 letters and names are not hyphenated, and a hyphenated layout must beat the unhyphenated one by 3 px per hyphen (Indonesian rules via pyphen). Text is drawn in Comic Neue Regular or Bold (`app/assets/fonts`, SIL OFL) chosen from the typography weight, capped at 1.2 × the original character size, in the original ink colour, with an outline when it is not inside a clean bright balloon. Symbols the font lacks (♪, ☆, full-width punctuation) are mapped or dropped instead of drawing empty boxes, and texts never overlap: balloons are placed first and later texts avoid the area already used. Sound effects are typeset last, in uppercase Bangers (SIL OFL), up to 0.6 × the shorter side of their box (at most 56 px), never hyphenated, black with a white outline (inverted on dark backgrounds); one whose box is mostly taken by dialogue is skipped.

The frontend reaches the backend through the Next.js rewrite proxy (`/backend/*`). `frontend/next.config.ts` raises its `proxyTimeout` (30 s by default, far shorter than a translation) and `proxyClientMaxBodySize` (10 MB by default, larger uploads are cut silently) for this.

The PDF response is the translated manga. Set `DRAW_DETECTIONS` / `DRAW_SPEAKERS` in `app/routes/manga.py` to `True` to draw the detection boxes and speaker links on top for debugging.

To test with a hosted model instead of the local Qwen, set an OpenAI-compatible endpoint in `backend/.env.local` (ignored by git; do not put keys in `.env`, which is committed), for example Gemini:

```
LLM_API_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_API_MODEL=gemini-3-flash-preview
LLM_API_KEY=<your Gemini API key>
```

Optional: `LLM_API_TEMPERATURE`, `LLM_API_REASONING_EFFORT`, `LLM_API_MAX_TOKENS` (default 8192). Hosted APIs receive the page text, so do not send Manga109 pages to them without your supervisor's approval (Manga109 license).

The tagger, OCR, and LLM download files from Hugging Face on first load (the tagger's model config, manga-ocr's `vocab.txt`, and the Qwen model of about 4.6 GB); afterwards the local cache is used. Without a CUDA build of PyTorch the LLM runs on the CPU in float32 and needs about 8 GB of RAM.

By default the response is a preview PDF with the detections, reading order, and speaker links drawn on each page. Add `?format=json` to receive:

- `pages`: the per-page structure every stage extends; its fields are documented in `build_page_layout` in `app/routes/manga.py`. All boxes are `[x0, y0, x1, y1]` in PDF points of the page.
- `llm_pages`: the same results combined into the page records the translation LLM expects (`build_llm_pages`). Texts with empty OCR output are left out.

## List

`GET /kai/manga/list` returns manga metadata, compact `cover_image` data URLs, and pagination metadata. It does not return the stored PDF contents. Supported query parameters:

- `page` and `per_page` (1–100 rows per page)
- `status` (one of `Reading`, `On-Hold`, `Dropped`, `Plan to Read`, `Completed`)
- `search` (title substring)
- `sort_by` (`created_date`, `last_updated_date`, `title`, `id`, or `page_count`; `created_at` and `updated_at` remain accepted as legacy aliases)
- `order` (`asc` or `desc`)

## Open manga PDF

`GET /kai/manga/get/<id>` streams the stored PDF inline for a browser PDF viewer. The endpoint only returns manga owned by the authenticated user.

`GET /kai/manga/page/<id>/<page_number>` renders one PDF page to a JPEG for the manga reader. `PUT /kai/manga/progress/<id>` accepts JSON `{ "last_read_page": <page number> }` to save reading progress. `PUT /kai/manga/edit/<id>` accepts either JSON metadata (`title`, `status`) or multipart form fields `title`, `status`, and optional image `cover` to update the cover together with other metadata.

The application migrates legacy `created_at` and `updated_at` columns to `created_date` and `last_updated_date` on startup, preserving their values and reconciling any partially migrated duplicate columns. It also adds missing cover, page-count, file-size, and reading-progress columns to existing `mangas` tables. For older records, the first list request generates missing cover metadata from the stored PDF.