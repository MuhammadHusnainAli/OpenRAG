# ── OpenRAG backend image (API, Celery worker and beat) ─────────────────────
FROM python:3.12-slim AS build

COPY --from=ghcr.io/astral-sh/uv:0.12.9 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

WORKDIR /app
# exact versions from uv.lock; this layer is only rebuilt when dependencies change
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

# bake in the BM25 model, reranker and tokenizer, so containers don't download them at runtime
ENV FASTEMBED_CACHE_PATH=/app/models/fastembed TIKTOKEN_CACHE_DIR=/app/models/tiktoken
RUN .venv/bin/python -c "import tiktoken; tiktoken.get_encoding('cl100k_base'); \
from fastembed import SparseTextEmbedding; SparseTextEmbedding('Qdrant/bm25'); \
from fastembed.rerank.cross_encoder import TextCrossEncoder; \
TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2')"


FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src:/app \
    PATH=/app/.venv/bin:$PATH \
    FASTEMBED_CACHE_PATH=/app/models/fastembed \
    TIKTOKEN_CACHE_DIR=/app/models/tiktoken \
    HF_HUB_OFFLINE=1 \
    TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata

# libmagic: content sniffing of uploads; tesseract: text in scanned pages. For more
# OCR languages add e.g. tesseract-ocr-deu here and set OCR_LANGUAGES=eng+deu.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libmagic1 tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m appuser && mkdir -p /data/uploads && chown appuser /data/uploads \
    && install -d -o appuser /gateway

WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY --from=build --chown=appuser /app/models ./models
COPY src ./src
COPY migrations ./migrations

USER appuser
EXPOSE 8000

# uvicorn's access log is off: it would print query strings (verification tokens,
# OAuth codes). The app logs requests itself, without them.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", \
     "--no-access-log", "--timeout-graceful-shutdown", "30"]
