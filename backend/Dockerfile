# AskDocs API. Runs anywhere Docker runs (port from $PORT, default 7860; runs as user 1000).
#   docker build -t askdocs-api backend                                  # models inside (~1 GB RAM)
#   docker build --build-arg WARM_MODELS=false -t askdocs-api backend    # Workers AI (512 MB)
#   docker run -p 7860:7860 --env-file .env -e DATABASE_URL=... askdocs-api
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    HF_HOME=/app/.cache/hf \
    HF_HUB_DISABLE_SYMLINKS_WARNING=1 \
    MODELS_CACHE_DIR=/app/.cache/models \
    UPLOAD_DIR=/app/.data/uploads \
    PDF_DIR=/app/.data/pdfs \
    TABLES_DIR=/app/.data/tables \
    PATH="/app/.venv/bin:$PATH"

RUN useradd --create-home --uid 1000 user
WORKDIR /app

# Dependencies first: this layer is reused until uv.lock changes. No dev or eval tools.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-default-groups --no-install-project

COPY README.md alembic.ini ./
COPY migrations ./migrations
COPY demo ./demo
COPY src ./src
RUN uv sync --frozen --no-dev --no-default-groups

# Download the models now, not on the first request. The tokenizer (a few MB, used to size the
# chunks) is always needed. A server that uses Cloudflare Workers AI for embeddings and
# reranking (the public demo) needs no model: build it with --build-arg WARM_MODELS=false.
ARG WARM_MODELS=true
RUN python -c "from tokenizers import Tokenizer; Tokenizer.from_pretrained('BAAI/bge-small-en-v1.5')" \
 && if [ "$WARM_MODELS" = "true" ]; then python -c "from askdocs.embeddings import FastEmbedEmbedder; \
from askdocs.retrieval.rerank import CrossEncoderReranker; \
FastEmbedEmbedder(cache_dir='/app/.cache/models'); \
CrossEncoderReranker(cache_dir='/app/.cache/models')"; fi

RUN mkdir -p /app/.data && chown -R user:user /app
USER user

EXPOSE 7860
# Migrations, then the API. --proxy-headers: the real client IP for rate limits comes from the
# host's proxy. --no-access-log: no IP addresses or URLs in the logs.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn askdocs.api.app:app --host 0.0.0.0 --port ${PORT:-7860} --proxy-headers --forwarded-allow-ips='*' --no-access-log"]
