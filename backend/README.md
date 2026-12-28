# KAI backend

The Flask API of [KAI](../README.md). It runs the manga translation pipeline and stores user accounts and their libraries in PostgreSQL.

- [Run it locally](#run-it-locally)
- [Configuration](#configuration)
- [Pipeline](#pipeline)
- [API](#api)
- [Troubleshooting](#troubleshooting)

## Run it locally

You need [Python 3.12](https://www.python.org/downloads/) and [PostgreSQL](https://www.postgresql.org/download/). An NVIDIA GPU with at least 4 GB of VRAM is recommended.

Run every command from the `backend` folder, because the settings files are read from the current folder.

### 1. Create the database

```bash
psql -U postgres -c "CREATE DATABASE kai;"
```

If Windows does not recognize `psql`, create a database named `kai` in pgAdmin instead. The backend creates the tables on its first start.

### 2. Install the Python packages

Create and activate a virtual environment:

```powershell
# Windows (PowerShell)
python -m venv env
env\Scripts\activate
```

```bash
# macOS and Linux
python3.12 -m venv env
source env/bin/activate
```

**With an NVIDIA GPU**, install the CUDA build of PyTorch first. On Windows, the default build only uses the CPU.

```bash
pip install "torch==2.14.1+cu130" "torchvision==0.29.1+cu130" --index-url https://download.pytorch.org/whl/cu130 --extra-index-url https://pypi.org/simple
```

This build needs a driver that supports CUDA 13.0 or newer. Run `nvidia-smi` to see the version yours supports.

Then install everything else:

```bash
pip install -r requirements.txt
```

### 3. Add the model files

The trained models are not in git: they are large, and they were trained on Manga109, whose license restricts sharing. Ask the authors for access and place the files like this:

```
backend/models/
├── best.pt                              panel, text, face, body, and sound-effect detection
├── encoder_model_quantized.onnx         text recognition (encoder)
├── decoder_model_quantized.onnx         text recognition (decoder)
├── manga_gatv2_speaker_attributor.pt    speaker of each text
├── identity/                            character identity
│   ├── config.json
│   └── embedder.pt
├── tagger_fp16.safetensors              panel and character tags
├── generator_fp16.safetensors           text removal
├── balloon_seg/                         balloon shapes
│   ├── config.json
│   ├── model.safetensors
│   └── yolo26s-seg.yaml
└── qwen35_2b_manga_lora/                adapter for the local translation model
```

If you were given access to the private Hugging Face repository, download it with:

```bash
hf auth login
hf download <owner>/<model-repository> --local-dir models
```

That repository does not include `qwen35_2b_manga_lora`. Ask for it separately, or [use a hosted model](#translate-with-a-hosted-model) instead.

If your tagger file has another name, such as `tagger_fp16_new.safetensors`, point to it in `.env.local`: `TAGGER_MODEL_PATH=models/tagger_fp16_new.safetensors`.

Three public files are downloaded from Hugging Face the first time they are needed: the base language model `Qwen/Qwen3.5-2B` (about 4.6 GB), the tagger configuration, and the text recognition vocabulary.

### 4. Create the settings file

Create `backend/.env.local`:

```env
SECRET_KEY=<a long random string>
JWT_SECRET_KEY=<another long random string>
HASH_METHOD=pbkdf2:sha256:600000
HASH_SALT_LENGTH=16

POSTGRES_USER=postgres
POSTGRES_PASSWORD=<your PostgreSQL password>
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_NAME=kai

LLM_ADAPTER=models/qwen35_2b_manga_lora
```

To generate a random string:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

`.env.local` is ignored by git and overrides `.env`. Keep passwords and API keys in `.env.local` only, because `.env` is committed.

### 5. Start the server

```bash
python run.py
```

The API runs at `http://127.0.0.1:5000`. Next, start the [frontend](../frontend/README.md), or test the pipeline directly:

```bash
curl -F "files=@page.jpg" http://127.0.0.1:5000/kai/manga/translate -o translated.pdf
```

In Windows PowerShell, type `curl.exe` instead of `curl`.

Models load when they are first used, so the first translation is the slowest. The log shows `Inference device: GPU (…)` or `CPU`, then the time each stage took.

## Configuration

Set these in `backend/.env.local`, then restart the server.

### Required

| Variable | Meaning |
|---|---|
| `SECRET_KEY`, `JWT_SECRET_KEY` | Random strings used to sign sessions and login tokens |
| `HASH_METHOD`, `HASH_SALT_LENGTH` | How passwords are hashed |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_NAME` | Database connection |
| `DATABASE_URL` | Use this instead of the `POSTGRES_*` variables for a hosted database, for example `postgresql://user:password@host/db?sslmode=require` |

### Translation model

By default, `Qwen/Qwen3.5-2B` runs on your own computer. With an NVIDIA GPU it is loaded in 4-bit. On the CPU it needs about 8 GB of RAM and is much slower.

| Variable | Meaning |
|---|---|
| `LLM_ADAPTER` | Folder of the fine-tuned adapter, relative to `backend/`. Without it the base model is used, and translations are clearly worse |
| `LLM_MODEL` | Another local base model |
| `LLM_LEVEL` | How much context the model receives (default `full`) |

#### Translate with a hosted model

Set these to use any OpenAI-compatible API instead of the local model. For example, with Gemini:

```env
LLM_API_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_API_MODEL=gemini-3-flash-preview
LLM_API_KEY=<your API key>
```

The text of each page is sent to that service. Do not send Manga109 pages without checking its license.

| Variable | Meaning |
|---|---|
| `LLM_API_MAX_TOKENS` | Longest answer allowed (default 8192) |
| `LLM_API_TEMPERATURE`, `LLM_API_REASONING_EFFORT` | Passed to the API when set |
| `LLM_API_EXTRA_BODY` | JSON merged into every request |
| `LLM_API_TOKEN_BUDGET` | `1` limits each answer by its number of lines, which stops a small model from looping |
| `LLM_API_COLD_START_WAIT` | Seconds to wait for an endpoint that is still starting |

<details>
<summary>Settings for the fine-tuned Qwen3.5-9B served with vLLM</summary>

```env
LLM_API_MAX_TOKENS=2048
LLM_API_TOKEN_BUDGET=1
LLM_API_EXTRA_BODY={"chat_template_kwargs": {"enable_thinking": false}, "temperature": 0, "repetition_penalty": 1.05}
```

</details>

### Other options

| Variable | Meaning |
|---|---|
| `CPU_AFFINITY` | CPU threads to use, for example `0-11`. On Intel CPUs with P-cores and E-cores, choosing the P-cores can make the local model up to twice as fast |
| `LOG_LEVEL` | Log detail (default `INFO`) |
| `YOLO_MODEL_PATH`, `OCR_MODEL_DIR`, `GATV2_MODEL_PATH`, `IDENTITY_MODEL_DIR`, `TAGGER_MODEL_PATH`, `INPAINT_WEIGHTS_PATH`, `BALLOON_MODEL_DIR`, `LAMA_REPO` | Use a model from another location |

## Pipeline

`app/ml/pipeline.py` runs the stages in this order. Each stage has its own module in `app/ml/`.

| # | Stage | Module | Model or method |
|---|---|---|---|
| 1 | Detect panels, texts, faces, bodies, and sound effects | `manga_element_detector.py` | YOLO |
| 2 | Merge duplicate boxes and sort them in reading order (right to left, top to bottom) | `page_layout.py` | Rules |
| 3 | Read the Japanese text | `manga_ocr.py` | Fine-tuned manga-ocr, ONNX INT8 on the CPU |
| 4 | Measure text size, weight, and color | `typography_analysis.py` | OpenCV |
| 5 | Link each text to its speaker | `speaker_to_text.py` | GATv2 |
| 6 | Recognize the same character across pages | `character_identity.py` | MobileNetV4 embeddings and clustering |
| 7 | Tag each panel; estimate the gender and emotion of each speaker | `manga_tagger.py`, `visual_context.py` | Fine-tuned WD EVA02 tagger |
| 8 | Translate each page using the results above | `context_aware_translator.py` | Qwen3.5 with a LoRA adapter, or a hosted API |
| 9 | Erase the Japanese text | `manga_lama.py` | LaMa |
| 10 | Find the shape of each balloon | `balloon_segmenter.py` | YOLO26s-seg |
| 11 | Fit and draw the Indonesian text | `automated_typesetter.py` | Font-size search with Indonesian hyphenation |

Two more modules support the stages: `manga_pdf.py` converts between PDFs and images, and `debug_overlay.py` draws detections and speaker links on the output when `DRAW_DETECTIONS` or `DRAW_SPEAKERS` is `True` in `pipeline.py`.

Good to know:

- Only one translation runs at a time. Uploads that arrive together wait for their turn.
- Text is erased only when it has a translation, so a failed line stays in Japanese instead of leaving an empty balloon.
- The translation still runs without the character identity and balloon models, with weaker results. If any other model is missing, it stops with an error message.

## API

Every path starts with `/kai`. Endpoints marked 🔒 need the header `Authorization: Bearer <access_token>`. Tokens last one hour. Errors are returned as `{"error": "message"}`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/authentication/register` | Create an account: `username`, `email`, `password` (JSON) |
| POST | `/authentication/login` | Log in with `email` and `password` (JSON); returns `access_token` and `refresh_token` |
| POST | `/manga/translate` | Translate a manga; returns a PDF |
| POST | `/manga/translate/jobs` | Start a translation in the background; returns a `job_id` |
| GET | `/manga/translate/jobs/<job_id>` | Get its status: `queued`, `running`, `done`, or `error` |
| GET | `/manga/translate/jobs/<job_id>/result` | Get the PDF when the status is `done` |
| POST 🔒 | `/manga/upload` | Save a manga to the library |
| GET 🔒 | `/manga/list` | List the library |
| GET 🔒 | `/manga/get/<id>` | Get the PDF of one manga |
| GET 🔒 | `/manga/page/<id>/<page>` | Get one page as a JPEG |
| PUT 🔒 | `/manga/progress/<id>` | Save the last page read: `last_read_page` (JSON) |
| PUT 🔒 | `/manga/edit/<id>` | Change `title`, `status`, or the `cover` image (JSON, or form data with a cover) |
| DELETE 🔒 | `/manga/delete/<id>` | Delete a manga |

### `POST /manga/translate`

Send form data with the field `files`: one PDF, or one or more PNG/JPG images in page order. The limit is 100 MB per request.

The answer is the translated PDF, sent when the whole manga is finished. Two response headers describe the run:

- `X-Stage-Timings`: seconds spent in each stage, as JSON.
- `X-Untranslated-Pages`: pages left in Japanese because their translation failed. It is absent when every page was translated.

Add `?format=json` to get the pipeline results instead of a PDF. This stops after the translation stage and returns `pages` (boxes, texts, speakers, tags, and translations), `llm_pages` (the input sent to the language model), `untranslated_pages`, and `timings`.

### Translation jobs

`/manga/translate` keeps the request open until the PDF is ready, which can take minutes. Many hosting services, including Hugging Face Spaces, may close a request that long, so the website uses a job instead:

1. `POST /manga/translate/jobs` with the same form data returns `202` and a `job_id`.
2. `GET /manga/translate/jobs/<job_id>` returns the `status`, checked every 3 seconds. When it is `error`, the response also has `error` and `code`.
3. `GET /manga/translate/jobs/<job_id>/result` returns the PDF with the same two headers as `/manga/translate`.

At most 5 jobs can be active; after that, new ones get `429`. Results are kept in memory for one hour and are lost when the server restarts. Run the backend with a single worker process, because each process has its own list of jobs.

### `POST /manga/upload`

Form data with `files` (PDFs and images, joined in order), `title`, and an optional `status`: `Reading`, `On-Hold`, `Dropped`, `Plan to Read` (default), or `Completed`.

### `GET /manga/list`

| Parameter | Values |
|---|---|
| `page`, `per_page` | Page number and rows per page (1 to 100, default 10) |
| `search` | Part of a title |
| `status` | One of the statuses above |
| `sort_by` | `created_date` (default), `last_updated_date`, `title`, `id`, or `page_count` |
| `order` | `desc` (default) or `asc` |

## Troubleshooting

| Problem | What to do |
|---|---|
| `The tagger model is not available on the server.` (or another model) | A file in `backend/models/` is missing or has another name. The log shows the path it looked for. Compare it with the [list above](#3-add-the-model-files). |
| `The translation model is not available on the server.` | Check that the `LLM_ADAPTER` folder exists. With a hosted model, check the API address and key. The log shows the exact cause. |
| `password authentication failed` or `connection refused` at startup | Check the `POSTGRES_*` values and that PostgreSQL is running. |
| `int() argument must be … not 'NoneType'` at startup | The settings were not found. Start the server from the `backend` folder and check that `.env.local` is there. |
| The log says `Inference device: CPU` although you have an NVIDIA GPU | Stop the server and install the [CUDA build of PyTorch](#2-install-the-python-packages) again. |
| The first translation seems stuck | It is probably downloading the language model. The terminal shows the progress. |

## Deployment

See the [Hugging Face Space guide](../deploy/hf_space/PANDUAN_DEPLOY.md) (in Indonesian).

The [LaMa](https://github.com/advimman/lama) source code in `third_party/lama` and the Comic Neue and Bangers fonts in `app/assets/fonts` belong to their authors and keep their own licenses.
