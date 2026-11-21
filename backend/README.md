# Manga library API

Library endpoints require a valid JWT access token in the `Authorization: Bearer <token>` header.

## Upload

`POST /kai/manga/upload` accepts multipart form fields `files` (one PDF or one or more PDF/image files), `title`, and optional `status`. Supported files are PDF, PNG, JPG, and JPEG (maximum request size: 100 MB). Uploaded files are combined into one PDF in selection order; images become individual PDF pages. The backend stores a compact JPEG rendering of the first page as the cover and records the page count, PDF size, and last-read page.

## Models

Each model lives in `app/ml/` with its path as a constant at the top of the module (overridable by an environment variable), is loaded on first use and then kept for the life of the process: `object_detection.py` (YOLO), `manga_ocr.py`, `gatv2.py`, `character_identity.py`, `panel_tagger.py`, `translator.py`, `inpainting_inference.py`, `balloon_segmenter.py`, plus `typography.py` and `typesetter.py`. `app/routes/manga.py` only renders the pages and chains the stages.

## GPU inference

Every model runs on the NVIDIA GPU when PyTorch can see one and on the CPU otherwise (the terminal logs `Inference device: ...` on the first translation). The PyPI build of PyTorch is CPU-only, so install the CUDA build after `pip install -r requirements.txt` (CUDA 13.0 works with drivers that report CUDA 13.0 or newer in `nvidia-smi`; stop the backend first, Windows locks the loaded DLLs):

```
pip install "torch==2.14.1+cu130" "torchvision==0.29.1+cu130" --index-url https://download.pytorch.org/whl/cu130 --extra-index-url https://pypi.org/simple
```

With a 4 GB GPU, a LaMa crop or tagger batch that runs out of GPU memory is redone on the CPU or image by image instead of failing. The OCR (ONNX INT8) stays on the CPU, and the local Qwen model only uses the GPU in 4-bit with `bitsandbytes` installed (`pip install bitsandbytes peft`). The tagger keeps its weights in fp16 and is moved to the CPU while the local LLM translates: with every model of the pipeline resident, PyTorch reserved 4.1 GB on the 4 GB RTX 3050 and Windows spilled VRAM into system memory, which slowed the translation several times; now the reserve stays at or below 3.4 GB.

On hybrid Intel CPUs (P- and E-cores), set `CPU_AFFINITY` in `.env.local` to the P-core threads (`0-11` on the i7-12650H): the local LLM's generation is bound by one Python thread launching GPU kernels, and when Windows ran it on an E-core a page took twice as long (5.7 instead of 12 tokens/s).

## Translate

`POST /kai/manga/translate` accepts `files` (one PDF or multiple PNG/JPG/JPEG images, without mixing PDFs and images). The pipeline currently runs:

1. Element detection with YOLO (`models/best.pt`, override with `YOLO_MODEL_PATH`): panel, text, face, body, onomatopoeia.
2. Reading order: duplicate boxes of the same class are merged, then panels and the texts inside each panel are ordered right to left and top to bottom. A landscape page is treated as a two-page spread and its right page is read first.
3. OCR with the fine-tuned manga-ocr, exported to ONNX and INT8-quantized (`models/encoder_model_quantized.onnx` and `models/decoder_model_quantized.onnx`, override the folder with `OCR_MODEL_DIR`): each text box is cropped with 10 px padding and read with beam search (2 beams; identical to 4 on the test page at half the time), giving `ja` on every text. It runs on the CPU: the INT8 model's integer ops are not supported by onnxruntime's CUDA provider and measured slower there.
   Sound effects (onomatopoeia boxes with a YOLO confidence of at least 0.5) are read too, without padding, and kept as `ja` only when the reading is short kana (at most 6 kana) with a mean token probability of at least 0.8; their raw reading is stored as `ocr`. On 500 Manga109 COO sound-effect annotations the current OCR model reads 88% right (ignoring punctuation, long-vowel marks and hiragana/katakana), 88% of the readings are kept and 95% of the kept ones are right; the earlier dialogue-only model (kept as `models/*_quantized_old.onnx`) read 38% right and kept 44%. Below a detection confidence of 0.5 the boxes are often dialogue or other writing (665 detections in 12 titles: translated SFX are 97.0% real SFX at 0.5 versus 91.4% without the threshold). Set `TRANSLATE_ONOMATOPOEIA = False` in `app/routes/manga.py` to leave all of them in Japanese.
4. Speaker-to-text with GATv2 (`models/manga_gatv2_speaker_attributor.pt`, override with `GATV2_MODEL_PATH`): each text is linked to the most likely character, or to none when the best score is below the threshold.
5. Character identity with MobileNetV4 (`models/identity/embedder.pt` and `config.json`, override the folder with `IDENTITY_MODEL_DIR`; trained in `skripsi/character/character.ipynb`): every character box is cropped like the training data (its face with a 15% margin, or the top 40% of its body when no face was detected, grayscale, 1170 px high render), embedded into 128 dimensions and clustered over the whole upload (average-linkage, cosine distance, threshold 0.30 chosen on the validation titles). Each character gets `identity` (`person-N`, the same for one person across panels and pages) and `identity_crop`. `build_llm_pages` then gives one speaker letter per person, shared by all pages of the upload in the order people first speak; a person's gender is the majority over all their appearances. On 11 unseen Manga109 test titles (one chapter = 10 images) it reached ARI 0.54 on face crops and 0.41 with the pipeline's face-or-head crops, against 0 without the stage; it still splits some people into two or three letters. Without the model files the stage is skipped with a warning and every character box keeps its own letter.
6. Panel tagging with the fine-tuned WD EVA02 tagger (`models/tagger_fp16.safetensors`, override with `TAGGER_MODEL_PATH`): each panel gets up to 10 Danbooru tags with probability above 0.8.
   Character context (`app/ml/character_context.py`): the same tagger runs on the face and body crop of every character that speaks, and its tags are mapped zero-shot to a gender and to the VisEmoComic emotions, stored as `gender`, `emotions` and `tags` on the character and sent to the LLM under "Karakter". On 670 VisEmoComic-labelled characters of the Manga109 test titles, face + body reached emotion macro-F1 0.560 / top-1 0.637 (face only 0.537 / 0.604, body only 0.516 / 0.555); gender is left out when face and body disagree without one being clearly confident.

7. Translation with Qwen3.5 (`Qwen/Qwen3.5-2B`, override with `LLM_MODEL`) and the LoRA adapter `models/qwen35_2b_manga_lora` (`LLM_ADAPTER=models/qwen35_2b_manga_lora`, relative to `backend/`), fine-tuned with QLoRA on teacher translations of pipeline output (distillation from gemini-3.1-flash-lite; scripts, data and results in `skripsi/bab4_hasil/llm`). On 22 test pages of unseen titles it scores chrF++ 35.4 against gemini-3-flash-preview references, against 26.1 for the base model and 59.0 for the teacher, with no format failures (base model: 10.3% of lines re-translated). Without `LLM_ADAPTER` the base model gets an extra instruction and one example, since with the plain prompt it copies the Japanese back. The stage results are combined into one record per page (`llm_pages`) and translated with the research prompt format (`[t01] terjemahan` per line, `full` context level by default, `LLM_LEVEL` to change). Lines the model skips, or answers with Japanese left in them or with runaway text (a small model can loop on one token), are translated again one by one. The result is stored as `translation` on every text. Kept sound effects follow the dialogue as lines marked `(SFX)`; the prompt then asks for a short Indonesian onomatopoeia or state word (with a few examples), and asterisks or quotes around the answer are removed.

8. Inpainting with LaMa (`models/generator_fp16.safetensors`, override with `INPAINT_WEIGHTS_PATH`; LaMa repository folder with `LAMA_REPO`) on a 1170 px high grayscale render of the page; the cleaned page replaces the original in the output PDF (pages with nothing to erase are kept as they are). Only texts that received a translation are erased, so a failed OCR or translation leaves the Japanese instead of a blank. Text in a bright balloon is erased glyph by glyph (dark components inside the box, grown towards the furigana side), which keeps balloon outlines, panel borders and nearby sound effects intact; text on artwork or dark backgrounds erases its whole box. Translated sound effects have their whole box erased (a caption drawn over the original left pieces of it visible); untranslated ones stay as drawn (`INPAINT_ONOMATOPOEIA`). It needs the LaMa repository, which is not vendored; clone it once into `backend/third_party` (ignored by git):

```
git clone https://github.com/advimman/lama.git third_party/lama
git -C third_party/lama checkout 786f5936b27fb3dacd2b1ad799e4de968ea697e7
```

9. Typography analysis (`app/ml/typography.py`, runs right after OCR on the original page): Canny edges and OpenCV estimate, per text, the Japanese character size, the stroke thickness (2 × ink area / edge length), the font weight (`bold` when stroke / size ≥ 0.105) and the ink and background gray levels. Sizes far from the page median (punctuation-only text, text over artwork) are replaced by the median. Stored as `typography` on every text.
10. Text rendering and automated typesetting (`app/ml/typesetter.py`, ported from the research repo and reworked; evaluation in `skripsi/bab4_hasil/typeset`). The area of each dialogue text is its speech balloon from a segmentation model (`app/ml/balloon_segmenter.py`: koharu YOLO26s-seg, fine-tuned from ShadowB/Manga109-panel-balloon-text-yolov26-segmentation on the MangaSeg annotations of Manga109; files in `models/balloon_seg/` (`model.safetensors`, `yolo26s-seg.yaml`, `config.json`, override with `BALLOON_MODEL_DIR`), loaded from the yaml + safetensors without pickle; 0.2 s and 390 MB of VRAM per page; `SEGMENT_BALLOONS` in `app/routes/manga.py`). It runs on the original page at the inpainting scale; the balloon covering at least half of a text box is that text's area, holes filled and eroded by 6% of its shorter side. Texts that share a balloon (Japanese columns detected separately) are joined into one block in reading order, dropping a translation already contained in the others (the LLM often repeats a sentence on both columns). Without a mask (text on artwork, narration, or no model files) the research flood fill on the cleaned page is used, and several texts in one such area keep the part nearer to their own box. The largest font size that fits is found by binary search (plus three sizes above) with line widths following the area's shape and the block centred for every line count tried (the research version only grew it down from the centre, so long texts shrank to fit the lower half of the balloon); the chosen lines are then re-broken so they fill their widths evenly. Dialogue has one size per page: the median of the sizes that fit the page's balloons x 1.2 is the cap (or 1.2 x the original character size when that is larger), instead of the research cap of 1.2 x the original character size. Words shorter than 7 letters are not hyphenated, a word gets at most one syllable break (a name's own hyphens always allowed), and a hyphenated layout must be more than 15% larger per hyphen (Indonesian rules via pyphen). Text is drawn in Comic Neue Regular or Bold (`app/assets/fonts`, SIL OFL) chosen from the typography weight, in the original ink colour, with an outline when it is not inside a clean bright balloon. Symbols the font lacks (♪, ☆, full-width punctuation) are mapped or dropped instead of drawing empty boxes, and texts never overlap: balloons are placed first and later texts avoid the area already used. Sound effects are typeset last, in uppercase Bangers (SIL OFL), up to 0.6 × the shorter side of their box (at most 56 px), never hyphenated, black with a white outline (inverted on dark backgrounds); one whose box is mostly taken by dialogue is skipped.

The frontend reaches the backend through the Next.js rewrite proxy (`/backend/*`). `frontend/next.config.ts` raises its `proxyTimeout` (30 s by default, far shorter than a translation) and `proxyClientMaxBodySize` (10 MB by default, larger uploads are cut silently) for this.

The PDF response is the translated manga. Set `DRAW_DETECTIONS` / `DRAW_SPEAKERS` in `app/routes/manga.py` to `True` to draw the detection boxes and speaker links on top for debugging.

To test with a hosted model instead of the local Qwen, set an OpenAI-compatible endpoint in `backend/.env.local` (ignored by git; do not put keys in `.env`, which is committed), for example Gemini:

```
LLM_API_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_API_MODEL=gemini-3-flash-preview
LLM_API_KEY=<your Gemini API key>
```

Optional: `LLM_API_TEMPERATURE`, `LLM_API_REASONING_EFFORT`, `LLM_API_MAX_TOKENS` (default 8192), and `LLM_API_EXTRA_BODY` (JSON merged into every request). For the fine-tuned Qwen3.5-9B served by vLLM (see `skripsi/bab4_hasil/llm/deploy/DEPLOY_HF.md`) use `LLM_API_MAX_TOKENS=2048`, `LLM_API_TOKEN_BUDGET=1` (each call gets the local model's budget of 64 + 48 tokens per line, so a looping answer cannot run into the 180 s timeout) and `LLM_API_EXTRA_BODY={"chat_template_kwargs": {"enable_thinking": false}, "temperature": 0, "repetition_penalty": 1.05}`, so it answers without thinking and decodes as it was evaluated. Hosted APIs receive the page text, so do not send Manga109 pages to them without your supervisor's approval (Manga109 license).

The tagger, OCR, and LLM download files from Hugging Face on first load (the tagger's model config, manga-ocr's `vocab.txt`, and the Qwen model of about 4.6 GB); afterwards the local cache is used. Without a CUDA build of PyTorch (or without `bitsandbytes`) the LLM runs on the CPU in float32 and needs about 8 GB of RAM. The adapter folder (`models/qwen35_2b_manga_lora`, about 87 MB) is not in git, like the other model files.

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