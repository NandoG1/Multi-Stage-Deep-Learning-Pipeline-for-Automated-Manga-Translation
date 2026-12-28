# KAI: Automated Manga Translation

KAI translates Japanese manga into Indonesian. Upload a PDF or page images, and it finds the text, works out who is speaking, translates it, erases the Japanese, and writes the Indonesian back into the balloons. The result is a PDF you can read in the browser or keep in your own library.

![A Japanese manga page next to the same page translated into Indonesian by KAI](docs/screenshots/before-after.jpg)

*Left: original page. Right: KAI's output, with no manual editing.*

## Screenshots

| Upload pages | Check the translation |
|---|---|
| ![Upload page with two manga pages ready to translate](docs/screenshots/translate.jpg) | ![Translated manga shown in the preview reader](docs/screenshots/result.jpg) |

| Library | Reader |
|---|---|
| ![Library with manga covers and reading status](docs/screenshots/library.jpg) | ![Reader with layout, reading direction, and page size settings](docs/screenshots/reader.jpg) |

More screens are in the [frontend README](frontend/README.md#screens).

## How it works

```mermaid
flowchart LR
    U([Browser]) --> F[Next.js frontend<br>port 3000]
    F -->|/backend/*| B[Flask backend<br>port 5000]
    B --> D[(PostgreSQL)]
    B --> P[Translation pipeline]
    P -.-> L[LLM: local Qwen3.5-2B<br>or a hosted API]
```

Every page goes through these stages:

1. **Find** panels, text, faces, bodies, and sound effects, then sort them in manga reading order.
2. **Read** the Japanese text and measure its typography.
3. **Understand** the scene: who says each line, which characters are the same person, and what is happening in each panel.
4. **Translate** each page with an LLM that receives all of that context.
5. **Redraw** the page: erase the Japanese, find the balloon shapes, and typeset the Indonesian text.

The [backend README](backend/README.md#pipeline) lists the model and source file behind each stage.

## Run it locally

You need about 15 GB of free disk space. Most of it is Python packages and the language model.

### 1. Install the tools

| Tool | Version | Notes |
|---|---|---|
| [Git](https://git-scm.com/downloads) | any | |
| [Python](https://www.python.org/downloads/) | 3.12 | |
| [Node.js](https://nodejs.org/) | 22 or newer | Includes npm |
| [PostgreSQL](https://www.postgresql.org/download/) | any supported version | Remember the password you set for the `postgres` user |
| NVIDIA GPU | 4 GB of VRAM or more | Optional. Without one everything runs on the CPU, much more slowly |

### 2. Download the project

```bash
git clone https://github.com/NandoG1/Multi-Stage-Deep-Learning-Pipeline-for-Automated-Manga-Translation.git
cd Multi-Stage-Deep-Learning-Pipeline-for-Automated-Manga-Translation
```

### 3. Add the model files

The trained models are not in this repository, because they are large and were trained on Manga109, whose license restricts sharing. Ask the authors for access, then put the files in `backend/models/`. The [backend README](backend/README.md#3-add-the-model-files) lists every file.

You can skip this step to try the interface: accounts, the library, and the reader work without the models. Only translating needs them.

### 4. Create the database

Run this in a terminal, or create a database named `kai` in pgAdmin:

```bash
psql -U postgres -c "CREATE DATABASE kai;"
```

The tables are created the first time the backend starts.

### 5. Set up and start the backend

These commands are for Windows PowerShell. For macOS and Linux, see the [backend README](backend/README.md#2-install-the-python-packages).

```powershell
cd backend
python -m venv env
env\Scripts\activate

# NVIDIA GPU only: install the CUDA build of PyTorch first
pip install "torch==2.14.1+cu130" "torchvision==0.29.1+cu130" --index-url https://download.pytorch.org/whl/cu130 --extra-index-url https://pypi.org/simple

pip install -r requirements.txt
```

Create a file named `backend/.env.local`, and replace the three values in angle brackets:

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

Then start the server from the `backend` folder:

```powershell
python run.py
```

It is ready when the terminal shows `Running on http://127.0.0.1:5000`. Leave it open.

### 6. Set up and start the frontend

In a second terminal, from the project folder:

```bash
cd frontend
npm install
npm run dev
```

### 7. Translate a page

1. Open <http://localhost:3000>.
2. Choose **Sign up**, create an account, then log in with it.
3. Drop a PDF or some page images on the upload box and choose **Translate to Indonesian**.
4. Check the pages, then choose **Add to library** to keep them.

The first translation takes several minutes longer than the rest, because it downloads the language model (about 4.6 GB) and loads every model. After that, expect roughly 15 to 25 seconds per page on a laptop RTX 3050 with 4 GB of VRAM.

If something does not work, see [Troubleshooting](backend/README.md#troubleshooting).

## Project structure

```
├── backend/          Flask API and the translation pipeline
│   ├── app/ml/       one module per pipeline stage
│   ├── app/routes/   account, translation, and library endpoints
│   └── models/       trained model files (not in git)
├── frontend/         Next.js website
├── deploy/hf_space/  deployment to a Hugging Face Space (guide in Indonesian)
└── docs/screenshots/ images used in these READMEs
```

- [Backend README](backend/README.md): setup in detail, configuration, pipeline, and API
- [Frontend README](frontend/README.md): setup, screens, and code structure
- [Deployment guide](deploy/hf_space/PANDUAN_DEPLOY.md): Hugging Face Space, in Indonesian

## Credits

The manga pages in the screenshots come from the [OpenMantra dataset](https://github.com/mantra-inc/open-mantra-dataset) (Hinami et al., [*Towards Fully Automated Manga Translation*](https://arxiv.org/abs/2012.14271), AAAI 2021), used under CC BY-NC 4.0. The artwork belongs to its original authors. The translated versions were made by KAI.
