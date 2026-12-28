# Hugging Face Space (Docker SDK, GPU) for the manga translator.
# One container: Next.js on 7860 (the Space's public port) and Flask/gunicorn on 127.0.0.1:5000,
# reached only through the Next.js /backend rewrite. Models come from a private model repo at
# start (download_models.py); the LLM is the Qwen3.5-9B Inference Endpoint (LLM_API_* settings).
# Layout of the Space repo (made by push_space.py): Dockerfile, README.md, start.sh,
# download_models.py, backend/, frontend/.

# ---------------------------------------------------------------- frontend build
FROM node:22-bookworm-slim AS frontend
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# The /backend rewrite target is fixed at build time. 127.0.0.1, not localhost: Node may resolve
# localhost to ::1 while gunicorn listens on IPv4.
ENV API_SERVER_URL=http://127.0.0.1:5000 NEXT_TELEMETRY_DISABLED=1
RUN npm run build

# ---------------------------------------------------------------- runtime
FROM python:3.12-slim-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends git libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=frontend /usr/local/bin/node /usr/local/bin/node

# Spaces run the container as UID 1000
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/home/user/.cache/huggingface \
    NEXT_TELEMETRY_DISABLED=1
WORKDIR /home/user/app

# PyTorch with CUDA 12.6 wheels (they bring their own CUDA libraries and run on older drivers than
# the cu130 build used on the development laptop); the pinned torch==2.14.1 in requirements.txt
# is then already satisfied.
COPY --chown=user backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir --user torch==2.14.1 torchvision==0.29.1 \
        --index-url https://download.pytorch.org/whl/cu126 \
 && pip install --no-cache-dir --user -r backend/requirements.txt gunicorn==23.0.0

# LaMa code (not vendored), at the commit the backend was developed with
RUN git clone https://github.com/advimman/lama.git backend/third_party/lama \
 && git -C backend/third_party/lama checkout 786f5936b27fb3dacd2b1ad799e4de968ea697e7

# public files the backend otherwise downloads on first use: manga-ocr vocabulary, tagger config
RUN python -c "from huggingface_hub import hf_hub_download as d; d('kha-white/manga-ocr-base', 'vocab.txt'); d('SmilingWolf/wd-eva02-large-tagger-v3', 'config.json')"

COPY --chown=user backend/ backend/
COPY --chown=user --from=frontend /app frontend
COPY --chown=user start.sh download_models.py ./

# Non-secret defaults; secrets and the endpoint URL are set in the Space settings.
ENV HASH_METHOD=pbkdf2:sha256:600000 \
    HASH_SALT_LENGTH=16 \
    LLM_API_MAX_TOKENS=2048 \
    LLM_API_TOKEN_BUDGET=1 \
    LLM_API_COLD_START_WAIT=900 \
    LLM_API_EXTRA_BODY='{"chat_template_kwargs": {"enable_thinking": false}, "temperature": 0, "repetition_penalty": 1.05}'

EXPOSE 7860
CMD ["bash", "start.sh"]
